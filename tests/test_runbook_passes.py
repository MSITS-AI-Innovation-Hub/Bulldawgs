"""Tests for runbook sources, the steps pass and the law pass (fake backend, synthetic text)."""
import json

from runbook_service import law, sources, steps

MANUAL = {
    "manual/PE-process-1.md": "# PE > Routine Case Review\n\nStatus: DRAFT\n\n## Agency draft content\n\n"
    "The Auditor selects cases from the district caseload. The Auditor completes the Case Review Instrument "
    "for each case. Results are sent to the Director of Program Evaluation within 10 days.",
    "manual/PE-shared_steps.md": "# PE > Shared\n\n## Agency draft content\n\nProgram staff receive prior notice.",
}
LAW = {"authority/state-code-10-20-9.md": "# State Code Ann. \u00a710-20-9\n\nCollection status: x\n\n"
       "The internal auditor shall be independent of the activities audited."}
META = {"authority/state-code-10-20-9.md.metadata.json": json.dumps({"metadataAttributes": {
    "citation": "State Code Ann. \u00a710-20-9", "source_url": "https://example.test/10-20-9", "edition_as_displayed": "2025"}})}


class Fake:
    def __init__(self, *replies, rows=()):
        self.replies, self.prompts, self.rows = list(replies), [], list(rows)

    def generate(self, system, user, max_tokens=2000):
        self.prompts.append(user)
        r = self.replies.pop(0)
        return r if isinstance(r, str) else json.dumps(r)

    def read_source(self, key):
        default = "" if key.startswith("authority/") else "# Empty\n\n## Agency draft content\n\n"
        return {**MANUAL, **LAW, **META}.get(key, default)

    def retrieve(self, query, division, document_type):
        return self.rows


BRIEF = {"division": "PE", "process": "pe_program_a", "process_title": "Routine Case Review of Program A and Program B",
         "summary": "A review is requested.", "description": "Review Program B cases in District 2.", "answers": [],
         "details": [{"name": "Location", "value": "District 2", "origin": "typed"}],
         "program": "", "location": "District 2", "period": "", "role": "Auditor"}


def manual_srcs():
    return [{"id": "M1", "type": "manual", "label": "PE > Routine Case Review", "key": "manual/PE-process-1.md",
             "text": MANUAL["manual/PE-process-1.md"]},
            {"id": "M2", "type": "manual", "label": "PE > Shared", "key": "manual/PE-shared_steps.md",
             "text": MANUAL["manual/PE-shared_steps.md"]}]


def step(**over):
    base = {"title": "Case Selection", "actor": "Auditor", "timing": "", "source": "M1",
            "action": "Cases are selected from the district caseload by the Auditor.",
            "quote": "The Auditor selects cases from the district caseload.",
            "forms": [{"name": "Case Review Instrument", "completed_by": "Auditor", "known": ["Location", "Bogus"]}]}
    base.update(over)
    return base


def steps_reply(*items, **over):
    base = {"prerequisites": [], "steps": list(items) or [step()], "gaps": []}
    base.update(over)
    return base


def test_manual_sources_read_process_then_common_files():
    srcs = sources.manual(BRIEF, Fake())
    assert [s["id"] for s in srcs][:2] == ["M1", "M2"]
    assert srcs[0]["key"] == "manual/PE-process-1.md"
    assert srcs[0]["text"].startswith("The Auditor selects")


def test_law_sources_fixed_files_then_scoped_search():
    rows = [{"content": {"text": "A state unit must keep records."}, "location": {"s3Location": {"uri": "s3://b/retrieval/dev/authority/45-cfr-75-303.md"}},
             "metadata": {"citation": "45 CFR \u00a775.303", "source_url": "https://example.test/75"}},
            {"content": {"text": "Out of scope text."}, "location": {"s3Location": {"uri": "s3://b/retrieval/dev/authority/2-cfr-200.md"}},
             "metadata": {"citation": "2 CFR Part 200"}}]
    srcs = sources.law(BRIEF, [{"n": 1, "title": "Case Selection"}], Fake(rows=rows))
    cites = [s["citation"] for s in srcs]
    assert cites[0] == "State Code Ann. \u00a710-20-9"
    assert "2 CFR Part 200" not in cites
    assert all(s["id"].startswith("L") and s["type"] == "authority" for s in srcs)
    assert srcs[0]["url"] == "https://example.test/10-20-9" and srcs[0]["edition"] == "2025"
    assert "Collection status" not in srcs[0]["text"]


def test_valid_step_kept_and_form_known_filtered():
    out = steps.draft(BRIEF, manual_srcs(), Fake(steps_reply()))
    s = out["steps"][0]
    assert s["n"] == 1 and s["actor"] == "Auditor"
    assert s["forms"] == [{"name": "Case Review Instrument", "completed_by": "Auditor", "known": ["Location"]}]


def test_step_with_unknown_source_or_missing_quote_dropped():
    bad = [step(source="M9"), step(quote="The Auditor flies to the moon.")]
    fake = Fake(steps_reply(*bad), steps_reply(*bad))
    out = steps.draft(BRIEF, manual_srcs(), fake)
    assert out["steps"] == [] and len(out["dropped"]) == 2


def test_form_not_named_in_manual_dropped():
    s = step(forms=[{"name": "Imaginary Form 7", "completed_by": "Auditor", "known": []}])
    out = steps.draft(BRIEF, manual_srcs(), Fake(steps_reply(s)))
    assert out["steps"][0]["forms"] == []


def test_actor_not_in_manual_becomes_not_stated():
    out = steps.draft(BRIEF, manual_srcs(), Fake(steps_reply(step(actor="Regional Wizard"))))
    assert out["steps"][0]["actor"] == steps.NOT_STATED


def test_invented_number_in_timing_removed():
    out = steps.draft(BRIEF, manual_srcs(), Fake(steps_reply(step(timing="Within 30 days"))))
    assert out["steps"][0]["timing"] == steps.NOT_STATED
    out = steps.draft(BRIEF, manual_srcs(), Fake(steps_reply(step(timing="Within 10 days"))))
    assert out["steps"][0]["timing"] == "Within 10 days"


def test_informal_step_triggers_one_repair():
    fake = Fake(steps_reply(step(action="You select cases from the caseload.")), steps_reply())
    out = steps.draft(BRIEF, manual_srcs(), fake)
    assert len(fake.prompts) == 2
    assert out["steps"][0]["action"].startswith("Cases are selected")


def test_still_informal_after_repair_is_dropped():
    s = step(action="You select cases from the caseload.")
    out = steps.draft(BRIEF, manual_srcs(), Fake(steps_reply(s), steps_reply(s)))
    assert out["steps"] == []


def law_srcs():
    return [{"id": "L1", "type": "authority", "citation": "State Code Ann. \u00a710-20-9", "label": "x",
             "url": None, "edition": "2025", "text": "The internal auditor shall be independent of the activities audited."}]


def req(**over):
    base = {"step": 1, "text": "The internal auditor shall be independent of the activities audited.",
            "source": "L1", "quote": "The internal auditor shall be independent of the activities audited", "pinpoint": ""}
    base.update(over)
    return base


STEPS = [{"n": 1, "title": "Case Selection", "action": "Cases are selected."}]


def test_requirement_kept_with_code_citation():
    out = law.map(BRIEF, STEPS, law_srcs(), Fake({"requirements": [req()]}))
    r = out["requirements"][0]
    assert r["step"] == 1 and r["citation"] == "State Code Ann. \u00a710-20-9"


def test_requirement_citing_manual_dropped():
    reqs = {"requirements": [req(source="M1")]}
    out = law.map(BRIEF, STEPS, law_srcs(), Fake(reqs, reqs))
    assert out["requirements"] == []


def test_out_of_range_step_becomes_law_only():
    out = law.map(BRIEF, STEPS, law_srcs(), Fake({"requirements": [req(step=99)]}))
    assert out["requirements"][0]["step"] is None


def test_overstated_force_dropped():
    r = req(text="The auditor must be independent.", quote="internal auditor be independent of the activities")
    srcs = law_srcs()
    srcs[0]["text"] = "The internal auditor be independent of the activities audited."
    out = law.map(BRIEF, STEPS, srcs, Fake({"requirements": [r]}, {"requirements": [r]}))
    assert out["requirements"] == []


def test_duplicate_requirement_quote_kept_once():
    out = law.map(BRIEF, STEPS, law_srcs(), Fake({"requirements": [req(), req(step=None)]}))
    assert len(out["requirements"]) == 1


def test_no_law_sources_makes_no_model_call():
    fake = Fake()
    assert law.map(BRIEF, STEPS, [], fake) == {"requirements": [], "dropped": []}
    assert fake.prompts == []


def test_actor_matches_plural_and_title_words():
    out = steps.draft(BRIEF, manual_srcs(), Fake(steps_reply(step(actor="Auditors"))))
    assert out["steps"][0]["actor"] == "Auditors"
    out = steps.draft(BRIEF, manual_srcs(), Fake(steps_reply(step(actor="Program Evaluation Director"))))
    assert out["steps"][0]["actor"] == "Program Evaluation Director"


def test_manual_or_guide_is_not_a_form():
    srcs = manual_srcs()
    srcs[0]["text"] += " The Case Review Manual guides the review."
    s = step(forms=[{"name": "Case Review Manual", "completed_by": "", "known": []}])
    out = steps.draft(BRIEF, srcs, Fake(steps_reply(s)))
    assert out["steps"][0]["forms"] == []


def test_pinpoint_is_read_from_the_source_not_the_model():
    srcs = law_srcs()
    srcs[0]["text"] = "(1) The internal auditor shall be independent of the activities audited."
    out = law.map(BRIEF, STEPS, srcs, Fake({"requirements": [req(pinpoint="(3)")]}))
    assert out["requirements"][0]["pinpoint"] == "(1)"
    out = law.map(BRIEF, STEPS, law_srcs(), Fake({"requirements": [req(pinpoint="(3)")]}))
    assert out["requirements"][0]["pinpoint"] == ""


def test_law_only_requirement_keeps_a_formal_title():
    out = law.map(BRIEF, STEPS, law_srcs(), Fake({"requirements": [req(step=None, title="Independence of the Review Function")]}))
    assert out["requirements"][0]["title"] == "Independence of the Review Function"
    out = law.map(BRIEF, STEPS, law_srcs(), Fake({"requirements": [req(step=None, title="Your independence")]}))
    assert out["requirements"][0]["title"] == ""


def test_overstated_prerequisite_triggers_repair():
    pre = {"text": "Prior notice must be given.", "source": "M2", "quote": "Program staff receive prior notice."}
    fake = Fake(steps_reply(prerequisites=[pre]), steps_reply())
    steps.draft(BRIEF, manual_srcs(), fake)
    assert len(fake.prompts) == 2


def test_gap_may_use_numbers_from_the_request_summary():
    brief = dict(BRIEF, summary="An audit dated November 14, 2026 is requested.")
    gap = {"text": "The manual does not state the deadline for the November 14, 2026 audit.", "why": "It sets the schedule."}
    out = steps.draft(brief, manual_srcs(), Fake(steps_reply(gaps=[gap])))
    assert out["gaps"] and not out["dropped"]


def test_overstated_requirement_triggers_repair():
    r = req(text="The auditor must be independent.", quote="internal auditor be independent of the activities")
    srcs = law_srcs()
    srcs[0]["text"] = "The internal auditor be independent of the activities audited."
    fixed = req(text="The internal auditor is to be independent.", quote="internal auditor be independent of the activities")
    fake = Fake({"requirements": [r]}, {"requirements": [fixed]})
    out = law.map(BRIEF, STEPS, srcs, fake)
    assert len(fake.prompts) == 2 and "must" in fake.prompts[1]
