"""Tests for staff edits to a runbook (synthetic runbook; no model calls)."""
import copy

import pytest

from runbook_service import editing
from runbook_service.errors import RunbookError

REQ = {"step": 1, "text": "The internal auditor shall be independent of the activities audited.",
       "citation": "State Code Ann. §10-20-9", "pinpoint": "(1)", "source": "L1",
       "quote": "shall be independent", "title": ""}
LAW = {"step": None, "text": "Audit reports shall be provided on a quarterly basis.",
       "citation": "State Code Ann. §10-20-17", "pinpoint": "(1)", "source": "L2",
       "quote": "provided on a quarterly basis", "title": "Quarterly Reporting"}


def base():
    steps = [
        {"id": "s1", "n": 1, "title": "Case Selection", "actor": "Auditor", "timing": "Not stated in the manual",
         "action": "Cases are selected from the district caseload.", "source": "M1", "quote": "selects cases",
         "forms": [{"name": "Case Review Instrument", "completed_by": "Auditor", "known": []}],
         "law_only": False, "label": "", "required_by": [REQ], "origin": "manual", "edited": False},
        {"id": "s2", "n": 2, "title": "Case Review", "actor": "Auditor", "timing": "Not stated in the manual",
         "action": "Each selected case is reviewed.", "source": "M1", "quote": "reviews each case",
         "forms": [], "law_only": False, "label": "", "required_by": [], "origin": "manual", "edited": False},
        {"id": "s3", "n": 3, "title": "Quarterly Reporting", "actor": "Not stated in the manual",
         "timing": "Not stated in the manual", "action": LAW["text"], "source": "L2", "quote": LAW["quote"],
         "forms": [], "law_only": True, "label": "Required by law; no procedure in the manual",
         "required_by": [LAW], "origin": "law", "edited": False}]
    return {"title": "Runbook: Case Review", "notice": "DRAFT", "purpose": "A case review is requested.",
            "details": [], "prerequisites": ["Access to the case system is in place."], "steps": steps,
            "forms": [{"name": "Case Review Instrument", "completed_by": "Auditor", "steps": [1], "known": [],
                       "status": "Not yet provided by the agency"}],
            "unsettled": [{"text": "The manual does not state the sample size.", "why": "It affects the count."},
                          {"text": "The manual contains no procedure for the legal requirements in Step 3 (x).",
                           "why": "w", "kind": "law_only"}],
            "references": {"laws": [], "basis": "b"}, "quality": {"dropped": 0, "law_only_steps": 1, "flags": []}}


def steps_of(rb):
    return copy.deepcopy(rb["steps"])


def test_editing_a_manual_step_marks_it_and_lists_the_change():
    rb = base()
    s = steps_of(rb)
    s[1]["action"] = "Each selected case is reviewed in full against the instrument."
    new, changes = editing.apply(rb, {"steps": s})
    assert new["steps"][1]["edited"] is True and new["steps"][1]["quote"] == "reviews each case"
    assert changes == ["Step 2 edited (action)"]
    assert rb["steps"][1]["edited"] is False  # the base is not changed


def test_adding_and_reordering_steps_renumbers_and_rebuilds_the_law_line():
    rb = base()
    s = steps_of(rb)
    s.insert(0, {"title": "Notice to Program Staff", "action": "Program staff are notified of the review."})
    new, changes = editing.apply(rb, {"steps": s})
    assert [x["n"] for x in new["steps"]] == [1, 2, 3, 4]
    added = new["steps"][0]
    assert added["origin"] == "staff" and added["id"] == "s4" and added["actor"] == "Not stated in the manual"
    assert "Step 1 added" in changes
    assert "Step 4" in new["unsettled"][-1]["text"] and new["unsettled"][-1]["kind"] == "law_only"
    assert new["forms"][0]["steps"] == [2]


def test_removing_a_manual_step_moves_its_requirement_to_a_law_only_step():
    rb = base()
    new, changes = editing.apply(rb, {"steps": steps_of(rb)[1:]})
    assert [x["title"] for x in new["steps"]] == ["Case Review", "Quarterly Reporting",
                                                   "Compliance with State Code Ann. §10-20-9 (1)"]
    moved = new["steps"][2]
    assert moved["law_only"] and moved["required_by"][0]["quote"] == "shall be independent"
    assert new["forms"] == []  # its only step was removed
    assert 'Former step 1 removed ("Case Selection")' in changes
    assert "Step 3 added for the legal requirement of former step 1" in changes
    assert "Steps 2 and 3" in new["unsettled"][-1]["text"]


def test_a_law_only_step_cannot_be_removed():
    rb = base()
    with pytest.raises(RunbookError) as err:
        editing.apply(rb, {"steps": steps_of(rb)[:2]})
    assert err.value.code == "LAW_STEP_REQUIRED"


@pytest.mark.parametrize("path,value", [
    (("required_by", 0, "quote"), "shall be fully independent"),
    (("required_by", 0, "citation"), "State Code Ann. §10-20-1"),
    (("required_by", 0, "text"), "The auditor should be independent."),
])
def test_law_fields_are_read_only(path, value):
    rb = base()
    s = steps_of(rb)
    s[0]["required_by"][0][path[2]] = value
    with pytest.raises(RunbookError) as err:
        editing.apply(rb, {"steps": s})
    assert err.value.code == "READ_ONLY_FIELD" and err.value.field == f"steps[0].required_by[0].{path[2]}"


def test_law_only_step_text_is_read_only_but_actor_and_notes_are_editable():
    rb = base()
    s = steps_of(rb)
    s[2]["action"] = "Reports are sent each year."
    with pytest.raises(RunbookError) as err:
        editing.apply(rb, {"steps": s})
    assert err.value.field == "steps[2].action"
    s = steps_of(rb)
    s[2]["actor"] = "Director of Internal Audit"
    s[2]["required_by"][0]["note"] = "The division sends the report with the quarterly summary."
    new, changes = editing.apply(rb, {"steps": s})
    assert new["steps"][2]["actor"] == "Director of Internal Audit" and new["steps"][2]["edited"]
    assert new["steps"][2]["required_by"][0]["note"].startswith("The division")
    assert "Requirement note changed on step 3" in changes


def test_informal_text_is_refused_with_the_field_path():
    rb = base()
    s = steps_of(rb)
    s[1]["action"] = "You review each case."
    with pytest.raises(RunbookError) as err:
        editing.apply(rb, {"steps": s})
    assert err.value.code == "INFORMAL_TEXT" and err.value.field == "steps[1].action"
    with pytest.raises(RunbookError) as err:
        editing.apply(rb, {"prerequisites": ["We need access."]})
    assert err.value.field == "prerequisites[0]"


def test_staff_steps_cannot_carry_law_and_unknown_steps_are_refused():
    rb = base()
    s = steps_of(rb) + [{"title": "Extra", "action": "Something is done.", "required_by": [REQ]}]
    with pytest.raises(RunbookError):
        editing.apply(rb, {"steps": s})
    s = steps_of(rb)
    s[0]["id"] = "s99"
    with pytest.raises(RunbookError) as err:
        editing.apply(rb, {"steps": s})
    assert err.value.code == "UNKNOWN_STEP"


def test_forms_completed_by_and_note_propagate_and_forms_cannot_be_added():
    rb = base()
    new, changes = editing.apply(rb, {"forms": [{"name": "case review instrument", "completed_by": "Program Auditor",
                                                 "note": "The 2026 version is used."}]})
    assert new["forms"][0]["completed_by"] == "Program Auditor" and new["forms"][0]["note"]
    assert new["steps"][0]["forms"][0]["completed_by"] == "Program Auditor"
    assert changes == ['Form "Case Review Instrument" edited']
    with pytest.raises(RunbookError) as err:
        editing.apply(rb, {"forms": [{"name": "New Form", "completed_by": "x"}]})
    assert err.value.code == "UNKNOWN_FORM"


def test_unsettled_edits_keep_the_server_built_law_line():
    rb = base()
    new, changes = editing.apply(rb, {"unsettled": [{"text": "The manual does not state the reporting format.",
                                                     "why": "It affects the summary."}]})
    assert [u.get("kind") for u in new["unsettled"]] == [None, "law_only"]
    assert new["unsettled"][0]["text"].endswith("reporting format.")
    assert changes == ["Matters not settled edited"]


def test_read_only_top_level_fields_and_no_change():
    rb = base()
    with pytest.raises(RunbookError):
        editing.apply(rb, {"bogus": 1})
    new, changes = editing.apply(rb, {"steps": steps_of(rb), "title": "ignored"})
    assert changes == [] and new["steps"] == rb["steps"]


def test_ensure_ids_upgrades_an_older_runbook():
    rb = base()
    for s in rb["steps"]:
        del s["id"], s["origin"], s["edited"]
    del rb["unsettled"][1]["kind"]
    rb["unsettled"][1]["text"] = "The manual contains no procedure for the legal requirements in Step 3 (x)."
    up = editing.ensure_ids(rb)
    assert [s["id"] for s in up["steps"]] == ["s1", "s2", "s3"] and up["steps"][2]["origin"] == "law"
    assert up["unsettled"][1]["kind"] == "law_only"


def test_refusal_messages_name_the_field_in_words_and_keep_the_path():
    rb = base()
    s = steps_of(rb)
    s[1]["action"] = "You review each case."
    with pytest.raises(RunbookError) as err:
        editing.apply(rb, {"steps": s})
    assert err.value.message.startswith('Step 2, "Action" uses first or second person (you).')
    assert err.value.field == "steps[1].action"
    s = steps_of(rb)
    s[0]["required_by"][0]["quote"] = "changed"
    with pytest.raises(RunbookError) as err:
        editing.apply(rb, {"steps": s})
    assert err.value.message.startswith('Step 1, requirement 1, "Source text" comes from the law')
    with pytest.raises(RunbookError) as err:
        editing.apply(rb, {"purpose": " "})
    assert err.value.message == "Purpose cannot be empty."
    assert "[" not in err.value.message
