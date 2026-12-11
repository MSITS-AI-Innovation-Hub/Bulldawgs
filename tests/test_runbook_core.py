"""Tests for the runbook catalog, text checks and budget meter (synthetic text only)."""
from pathlib import Path

import pytest

from runbook_service import budget, catalog, checks

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "content" / "retrieval" / "2026-11-13" / "payload"


def test_catalog_has_four_divisions_with_processes():
    spec = catalog.load()
    assert set(spec["divisions"]) == {"PE", "IA", "QA", "CR"}
    for div in spec["divisions"]:
        procs = catalog.processes(div)
        assert procs and all({"id", "title", "manual"} <= set(p) for p in procs)
        assert catalog.division(div)["law_scope"]
    ids = [p["id"] for d in spec["divisions"] for p in catalog.processes(d)]
    assert len(ids) == len(set(ids))


def test_catalog_keys_exist_in_local_package():
    if not PACKAGE.exists():
        pytest.skip("local retrieval package not present")
    for div in catalog.load()["divisions"]:
        info = catalog.division(div)
        keys = info["common"] + info["law_files"] + [k for p in catalog.processes(div) for k in p["manual"]]
        for key in keys:
            assert (PACKAGE / key).exists(), key


def test_process_lookup():
    assert catalog.process("PE", "pe_program_a")["title"].startswith("Routine Case Review")
    assert catalog.process("PE", "dds_saor") is None
    assert catalog.process("XX", "pe_program_a") is None


def test_quote_matches_across_punctuation_and_breaks():
    assert checks.quote_in("the sample \u201cis\u201d drawn", "- The sample is\ndrawn.")
    assert not checks.quote_in("the sample is not drawn", "The sample is drawn.")
    assert not checks.quote_in("", "anything")


def test_quote_window_pads_around_quote():
    text = "a " * 400 + "needle phrase here " + "b " * 400
    window = checks.quote_window(text, "needle phrase", pad=20)
    assert "needle phrase" in window and len(window) < 80
    assert checks.quote_window(text, "absent words", pad=20) == "absent words"


def test_informal_finds_first_and_second_person():
    assert checks.informal("Your team will review") == ["your"]
    assert checks.informal("I and we review; ours too") == ["i", "we", "ours"]
    assert checks.informal("The case is reviewed by the auditor.") == []
    assert checks.informal("Staff in the US region") == []


def test_overstates_force():
    assert checks.overstates_force("Staff must log it", "staff log it")
    assert not checks.overstates_force("Staff must log it", "staff shall log it")
    assert not checks.overstates_force("Staff log it", "staff log it")


def test_meter_limits_persist(tmp_path):
    path = tmp_path / "budget.json"
    meter = budget.Meter(path, limits={**budget.LIMITS, "model_calls": 1})
    meter.reserve_model()
    meter.record_model(10, 5)
    with pytest.raises(budget.BudgetExceeded):
        meter.reserve_model()
    again = budget.Meter(path, limits={**budget.LIMITS, "model_calls": 1})
    with pytest.raises(budget.BudgetExceeded):
        again.reserve_model()
    assert again.totals()["model_calls"] == 1


def test_meter_cost_and_usd_limit(tmp_path):
    meter = budget.Meter(tmp_path / "b.json")
    meter.reserve_model()
    meter.record_model(1_000_000, 1_000_000)
    assert meter.totals()["usd"] == pytest.approx(19.80)
    tight = budget.Meter(tmp_path / "b.json", limits={**budget.LIMITS, "usd": 19.0})
    with pytest.raises(budget.BudgetExceeded):
        tight.reserve_model()


def test_meter_guardrail_limit(tmp_path):
    meter = budget.Meter(tmp_path / "g.json", limits={**budget.LIMITS, "guardrail_calls": 2})
    meter.reserve_guardrail()
    meter.reserve_guardrail()
    with pytest.raises(budget.BudgetExceeded):
        meter.reserve_guardrail()


def test_will_is_not_must():
    assert checks.overstates_force("The email must include the date", "the email will include the date")


def test_pinpoint_for_quote_uses_the_marker_before_it():
    text = "* (1) Reports are sent quarterly.\n  * (2) Names are not disclosed.\n  * (3) Staff have access.\nThe director keeps records confidential."
    assert checks.pinpoint_for(text, "The director keeps records confidential") == "(3)"
    assert checks.pinpoint_for(text, "Names are not disclosed") == "(2)"
    assert checks.pinpoint_for("No markers here at all.", "markers here") == ""


def test_pinpoint_for_joins_the_parent_paragraph():
    text = ("(a) General. The agency works with the State.\n\n(b) Duties of the agency:\n\n(1) Review rules;\n\n"
            "(c) Duties of the State:\n\n(1) Provide management;\n\n(2) Provide a quality assurance function;\n")
    assert checks.pinpoint_for(text, "Provide a quality assurance function") == "(c)(2)"
    assert checks.pinpoint_for(text, "Review rules") == "(b)(1)"
    assert checks.pinpoint_for(text, "The agency works with the State") == "(a)"


def test_pinpoint_for_ignores_acronyms_in_parentheses():
    text = "The unit makes a fraud\n(RPC) referral.\nThe unit records data on cases reviewed."
    assert checks.pinpoint_for(text, "records data on cases reviewed") == ""
    text = "(1) Reports are filed.\n\n(2) Names are kept private:\n\n(i) by staff;\n\n(ii) by the director."
    assert checks.pinpoint_for(text, "by the director") == "(2)(ii)"


def test_informal_skips_roman_numeral_i_after_a_heading_word():
    assert checks.informal("Funds are spent under Title I of the Act and Part I of the plan.") == []
    assert checks.informal("Section I and Appendix I apply.") == []
    assert checks.informal("I review the cases.") == ["i"]
    assert checks.informal("The cases I review are closed.") == ["i"]
