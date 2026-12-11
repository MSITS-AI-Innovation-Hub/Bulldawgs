"""Tests for the runbook planner: file index, law table, reading list and question filters."""
import json

import pytest

from runbook_service import catalog, clarify, editing, index, service, sources
from runbook_service.errors import RunbookError

S = "§"
THIN_PROCESS = ("# IA > Specialty Audits\n\n## Agency draft content\n\n## Objective: What the Auditor Looks For\n\n"
                "Not provided: input required from the agency.\n\n## Procedure Steps\n\nNot provided: input required from the agency.\n")
BIG_LAW = "# 2 CFR Part 200\n\n" + "x " * 12000 + "\n§ 200.303 Internal controls.\n\nThe recipient must establish internal controls.\n" \
          + "\n§ 200.320 Procurement methods.\n\nMicro-purchases may be awarded.\n"


def law_file(cite, body):
    return f"# {cite}\n\n{body}"


FILES = {
    "manual/PE-process-1.md": "# PE > Routine\n\n## Agency draft content\n\n## Procedure Steps\n\nThe Auditor selects six cases.\n",
    "manual/PE-shared_steps.md": "# PE > Shared\n\n## Agency draft content\n\nProgram staff receive prior notice.",
    "manual/PE-feedback.md": "# PE > Feedback\n\n## Agency draft content\n\nRecords are returned.",
    "manual/PE-overview.md": "# PE > Overview\n\n## Agency draft content\n\nOverview text.",
    "manual/PE-training.md": "# PE > Training\n\n## Agency draft content\n\nAuditors attend training.",
    "manual/QA-roles.md": "# QA > Roles\n\n## Agency draft content\n\nRoles.",
    "manual/DIR-objectives.md": "# Introduction > Objectives\n\n## Agency draft content\n\nObjectives.",
    "manual/IA-process-3.md": THIN_PROCESS,
    "authority/state-code-10-20-9.md": law_file(f"State Code Ann. {S}10-20-9", "The internal auditor shall be independent."),
    "authority/state-code-10-20-17.md": law_file(f"State Code Ann. {S}10-20-17", "Audit reports shall be confidential."),
    "authority/2-cfr-200.md": BIG_LAW,
}
CITES = {"authority/state-code-10-20-9.md": f"State Code Ann. {S}10-20-9",
         "authority/state-code-10-20-17.md": f"State Code Ann. {S}10-20-17", "authority/2-cfr-200.md": "2 CFR Part 200"}


def built_index():
    return index.build({k: (v, {"citation": CITES[k]} if k in CITES else None) for k, v in FILES.items()})


class Fake:
    def __init__(self, *replies, rows=(), idx=True):
        self.replies, self.prompts, self.queries, self.rows = list(replies), [], [], list(rows)
        self.idx = json.dumps(built_index()) if idx else ""

    def generate(self, system, user, max_tokens=2000):
        self.prompts.append(user)
        r = self.replies.pop(0)
        return r if isinstance(r, str) else json.dumps(r)

    def check_input(self, text):
        pass

    def check_grounding(self, source, query, text):
        return {"passed": True, "summary": "passed"}

    def read_source(self, key):
        if key == index.KEY:
            return self.idx
        if key.endswith(".metadata.json"):
            k = key[:-len(".metadata.json")]
            return json.dumps({"metadataAttributes": {"citation": CITES[k]}}) if k in CITES else ""
        return FILES.get(key, "# Empty\n\n## Agency draft content\n\n")

    def retrieve(self, query, division, document_type):
        self.queries.append(query)
        return self.rows


def test_index_splits_large_law_files_by_section_and_flags_missing_procedures():
    files = index.by_key(built_index())
    anchors = [s["anchor"] for s in files["authority/2-cfr-200.md"]["sections"]]
    assert anchors == ["§ 200.303 Internal controls.", "§ 200.320 Procurement methods."]
    assert "sections" not in files["authority/state-code-10-20-9.md"]
    assert files["manual/IA-process-3.md"]["procedure_missing"] is True
    assert files["manual/PE-process-1.md"]["procedure_missing"] is False
    assert files["manual/PE-process-1.md"]["division"] == "PE"
    assert "selects six cases" not in json.dumps(built_index())


def test_missing_index_is_empty_not_an_error():
    assert index.load(Fake(idx=False)) == {"files": []}


def test_planner_index_lists_division_director_and_table_laws_only():
    rows = index.for_planner(built_index(), "PE", [r["prefix"] for r in catalog.division("PE")["law_table"]])
    keys = {r["key"] for r in rows}
    assert "manual/PE-training.md" in keys and "manual/DIR-objectives.md" in keys
    assert "manual/QA-roles.md" not in keys and "authority/2-cfr-200.md" not in keys
    assert "authority/state-code-10-20-17.md" in keys


def test_law_rule_takes_the_longest_prefix():
    assert catalog.law_rule("PE", f"State Code Ann. {S}10-20-9")["applies"] == "governs"
    assert catalog.law_rule("PE", f"State Code Ann. {S}10-20-17")["applies"] == "ask"
    assert catalog.law_rule("PE", "2 CFR Part 200") is None


def test_ask_laws_apply_only_after_a_yes():
    cite = f"State Code Ann. {S}10-20-17"
    prefix = f"State Code Ann. {S}10-20"
    assert not catalog.law_applies("PE", cite, {})
    assert not catalog.law_applies("PE", cite, {prefix: "not sure"})
    assert catalog.law_applies("PE", cite, {prefix: "yes"})
    assert catalog.law_applies("IA", cite, {})


LAW_Q = catalog.law_question(next(r for r in catalog.division("PE")["law_table"] if r["applies"] == "ask"))


def payload(**over):
    base = {"division": "PE", "process": "pe_program_a", "program": "", "location": "District 2", "period": "",
            "role": "Auditor", "description": "A routine case review of closed cases in District 2.", "answers": [], "round": 1}
    base.update(over)
    return base


def reply(**over):
    base = {"in_scope": True, "process": "pe_program_a", "ready": True, "summary": "A routine case review is requested.",
            "details": [], "questions": [], "read": []}
    base.update(over)
    return base


def test_planner_sees_common_files_and_index():
    fake = Fake(reply())
    clarify.turn(payload(), fake)
    assert "Program staff receive prior notice" in fake.prompts[0]
    assert "manual/PE-training.md" in fake.prompts[0]


def test_law_question_is_asked_by_code_until_answered():
    out = clarify.turn(payload(), Fake(reply()))
    assert out["status"] == "questions"
    assert [(q["kind"], q["text"], q["choices"]) for q in out["questions"]] == [("law", LAW_Q, ["Yes", "No", "Not sure"])]
    done = clarify.turn(payload(answers=[{"question": LAW_Q, "answer": "Yes"}], round=2), Fake(reply()))
    assert done["brief"]["law_answers"] == {f"State Code Ann. {S}10-20": "yes"}


def test_choices_with_invented_numbers_are_dropped_and_kinds_kept():
    qs = [{"kind": "conflict", "text": "The manual covers open cases; which cases are meant?", "why": "",
           "choices": ["Closed cases only", "The manual's mix of statuses"], "quote": "The Auditor selects six cases."},
          {"kind": "scope", "text": "How many cases should be sampled?", "why": "", "choices": ["six", "10 cases", "20 cases"]},
          {"kind": "made-up", "text": "Which caseload is reviewed?", "why": "", "choices": []},
          {"kind": "branch", "text": "Was the matter sent to an outside agency first?", "why": "", "choices": [],
           "quote": "Matters go to an outside agency."},
          {"kind": "scope", "text": "Should 25 cases be reviewed this time?", "why": "", "choices": []}]
    out = clarify.turn(payload(), Fake(reply(ready=False, questions=qs)))
    got = {q["text"]: q for q in out["questions"]}
    assert got["The manual covers open cases; which cases are meant?"]["kind"] == "conflict"
    assert got["How many cases should be sampled?"]["choices"] == ["six"]
    assert got["Which caseload is reviewed?"]["kind"] == "scope"
    assert "Should 25 cases be reviewed this time?" not in got
    assert "Was the matter sent to an outside agency first?" not in got      # its quote is not in the manual


def test_reading_list_is_checked_against_index_and_scope():
    read = [{"key": "manual/PE-training.md", "why": "training"},
            {"key": "manual/QA-roles.md", "why": "other division"},
            {"key": "manual/PE-process-1.md", "why": "already read"},
            {"key": "manual/DIR-objectives.md", "why": "director"},
            {"key": "manual/nope.md", "why": "not indexed"},
            {"key": "authority/state-code-10-20-17.md", "why": "law"}]
    answers = [{"question": LAW_Q, "answer": "No"}]
    out = clarify.turn(payload(answers=answers, round=2), Fake(reply(read=read)))
    assert [r["key"] for r in out["brief"]["read"]] == ["manual/PE-training.md", "manual/DIR-objectives.md",
                                                        "authority/state-code-10-20-17.md"]


def test_large_law_file_needs_a_valid_section():
    p = payload(division="IA", process="ia_specialty")
    read = [{"key": "authority/2-cfr-200.md", "section": "", "why": "whole file"},
            {"key": "authority/2-cfr-200.md", "section": "§ 200.999 Made up.", "why": "bad"},
            {"key": "authority/2-cfr-200.md", "section": "§ 200.303 Internal controls.", "why": "controls"}]
    out = clarify.turn(p, Fake(reply(process="ia_specialty", read=read)))
    assert out["brief"]["read"] == [{"key": "authority/2-cfr-200.md", "section": "§ 200.303 Internal controls.",
                                     "why": "controls"}]


BRIEF = {"division": "PE", "process": "pe_program_a", "summary": "A routine case review is requested.",
         "details": [], "description": "Review cases.", "answers": []}


def test_brief_read_list_outside_division_is_refused():
    with pytest.raises(RunbookError):
        service.validate_brief(dict(BRIEF, read=[{"key": "manual/QA-roles.md"}]))
    with pytest.raises(RunbookError):
        service.validate_brief(dict(BRIEF, law_answers={"2 CFR": "yes"}))
    ok = service.validate_brief(dict(BRIEF, read=[{"key": "manual/DIR-objectives.md"}],
                                     law_answers={f"State Code Ann. {S}10-20": "no"}))
    assert ok["read"][0]["key"] == "manual/DIR-objectives.md" and ok["law_answers"]


def full_brief(**over):
    b = service.validate_brief(BRIEF)
    b.update(over)
    return b


def test_manual_sources_add_the_reading_list():
    srcs = sources.manual(full_brief(read=[{"key": "manual/PE-training.md", "section": "", "why": ""}]), Fake())
    assert srcs[-1]["key"] == "manual/PE-training.md"


def test_law_sources_follow_the_table_and_search_once_per_step():
    row = {"content": {"text": "Audit reports shall be confidential."}, "metadata": {"citation": f"State Code Ann. {S}10-20-17"},
           "location": {"s3Location": {"uri": "s3://b/retrieval/dev/authority/state-code-10-20-17.md"}}}
    steps = [{"n": 1, "title": "Selection", "action": "Cases are selected."}, {"n": 2, "title": "Report", "action": "A report is sent."}]
    fake = Fake(rows=[row])
    cites = [s["citation"] for s in sources.law(full_brief(), steps, fake)]
    assert f"State Code Ann. {S}10-20-17" not in cites      # "ask" law, not answered yes
    assert len(fake.queries) == 3
    yes = full_brief(law_answers={f"State Code Ann. {S}10-20": "yes"})
    assert f"State Code Ann. {S}10-20-17" in [s["citation"] for s in sources.law(yes, steps, Fake(rows=[row]))]


def test_law_section_from_the_reading_list_is_read_alone():
    b = full_brief(division="IA", process="ia_specialty", process_title="Specialty Audits",
                   read=[{"key": "authority/2-cfr-200.md", "section": "§ 200.303 Internal controls.", "why": ""}])
    srcs = sources.law(b, [], Fake())
    sec = next(s for s in srcs if s["citation"] == "2 CFR Part 200")
    assert "must establish internal controls" in sec["text"] and "Micro-purchases" not in sec["text"]


def test_empty_manual_section_builds_a_law_runbook_with_an_agency_list(tmp_path):
    b = dict(BRIEF, division="IA", process="ia_specialty")
    steps_reply = {"prerequisites": [], "steps": [], "gaps": []}
    law_reply = {"requirements": [{"step": None, "text": "Audit reports shall be confidential.", "source": "L1",
                                   "quote": "Audit reports shall be confidential.", "pinpoint": "", "title": "Confidential Reports"}]}

    class IAFake(Fake):
        def read_source(self, key):
            if key == "authority/state-admin-rule-1.md" or key == "authority/45-cfr-75-303.md":
                return ""
            if key == "authority/state-code-10-20-17.md.metadata.json":
                return json.dumps({"metadataAttributes": {"citation": f"State Code Ann. {S}10-20-17"}})
            return super().read_source(key)

    fake = IAFake(steps_reply, law_reply)
    status, body = service.handle("draft", {"brief": b}, fake, runs=tmp_path)
    assert status == 200, body
    rb = body["runbook"]
    assert [s["law_only"] for s in rb["steps"]] == [True]
    assert rb["steps"][0]["title"] == "Confidential Reports"
    assert any(x["kind"] == "section" and "Procedure Steps" in x["text"] for x in rb["agency_to_supply"])
    assert "What the Agency Must Write First" in body["html"]
    assert "The manual gives no procedure for this process" in fake.prompts[-1]


def test_no_steps_still_422_when_the_manual_has_a_procedure(tmp_path):
    status, body = service.handle("draft", {"brief": BRIEF}, Fake({"prerequisites": [], "steps": [], "gaps": []}), runs=tmp_path)
    assert status == 422 and body["error"]["code"] == "NO_STEPS"


def test_editing_accepts_a_runbook_that_carries_the_agency_list():
    rb = {"title": "T", "notice": "N", "purpose": "A review is requested.", "details": [], "prerequisites": [],
          "steps": [], "forms": [], "unsettled": [], "references": {"laws": [], "basis": ""},
          "quality": {"dropped": 0, "law_only_steps": 0, "flags": []},
          "agency_to_supply": [{"text": "Agency to supply: the Survey.", "kind": "form"}]}
    out, _ = editing.apply(rb, dict(rb, purpose="A routine review is requested."))
    assert out["agency_to_supply"] == rb["agency_to_supply"]


def test_a_question_already_answered_is_not_asked_again():
    asked = "What is the payroll source that will be used to verify DCW attendance for this caseload?"
    qs = [{"kind": "scope", "text": "What payroll source will be used to verify DCW attendance for the caseload?", "why": "", "choices": []},
          {"kind": "branch", "text": "Will contacts be home visits or phone calls?", "why": "", "choices": [],
           "quote": "Records are returned."}]
    answers = [{"question": asked, "answer": "No preference; follow the manual."}, {"question": LAW_Q, "answer": "No"}]
    out = clarify.turn(payload(answers=answers, round=2), Fake(reply(ready=False, questions=qs)))
    assert [q["text"] for q in out["questions"]] == ["Will contacts be home visits or phone calls?"]


def test_legal_advice_request_gets_its_own_refusal():
    with pytest.raises(RunbookError) as err:
        clarify.turn(payload(), Fake(reply(in_scope=False, legal_advice=True)))
    assert err.value.code == "LEGAL_ADVICE" and "legal counsel" in err.value.message


def test_law_section_named_in_the_request_is_read_without_the_planner():
    b = full_brief(division="IA", process="ia_specialty", process_title="Specialty Audits",
                   description="A specialty audit of purchasing that covers internal controls.")
    srcs = sources.law(b, [], Fake())
    assert any("must establish internal controls" in s["text"] for s in srcs)


def test_law_only_steps_are_capped_when_the_manual_has_steps():
    from runbook_service import law
    srcs = [{"id": "L1", "type": "authority", "citation": "c", "text": " ".join(f"Rule {c} shall apply." for c in "abcdef")}]
    reqs = [{"step": None, "text": f"Rule {c} shall apply.", "source": "L1", "quote": f"Rule {c} shall apply.", "pinpoint": "", "title": ""}
            for c in "abcdef"]
    steps = [{"n": 1, "title": "T", "action": "A"}]
    out = law.map(dict(BRIEF, process_title="P"), steps, srcs, Fake({"requirements": reqs}))
    assert len(out["requirements"]) == law.MAX_LAW_ONLY
    built = law.map(dict(BRIEF, process_title="P"), [], srcs, Fake({"requirements": reqs}), law_built=True)
    assert len(built["requirements"]) == 6


def test_an_unreadable_index_falls_back_to_the_old_behaviour(tmp_path):
    """Before the Lambda may read the index (or if S3 refuses), turn and draft still work without a reading list."""
    class NoIndex(Fake):
        def read_source(self, key):
            if key == index.KEY:
                raise PermissionError("AccessDenied")
            return super().read_source(key)
    out = clarify.turn(payload(answers=[{"question": LAW_Q, "answer": "No"}], round=2),
                       NoIndex(reply(read=[{"key": "manual/PE-training.md", "why": ""}])))
    assert out["status"] == "ready" and out["brief"]["read"] == []
    srcs = sources.law(full_brief(), [{"n": 1, "title": "T", "action": "A"}], NoIndex())
    assert srcs and srcs[0]["citation"] == f"State Code Ann. {S}10-20-9"


def test_a_brief_from_the_old_api_still_drafts(tmp_path):
    """A brief without read or law_answers (made before this change) is valid and drafts as before."""
    old = {k: v for k, v in BRIEF.items()}
    status, body = service.handle("draft", {"brief": old}, Fake(
        {"prerequisites": [], "gaps": [], "steps": [{"title": "Case Selection", "actor": "Auditor", "timing": "", "source": "M1",
                                                     "action": "Six cases are selected by the Auditor.",
                                                     "quote": "The Auditor selects six cases.", "forms": []}]},
        {"requirements": []}), runs=tmp_path)
    assert status == 200, body
    assert body["runbook"]["steps"][0]["title"] == "Case Selection"
