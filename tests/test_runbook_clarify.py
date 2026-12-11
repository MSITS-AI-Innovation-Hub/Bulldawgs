"""Tests for the runbook clarify pass, with a fake backend and synthetic text."""
import json

import pytest

from runbook_service.errors import RunbookError
from runbook_service import catalog, clarify

LAW_Q = catalog.law_question(next(r for r in catalog.division("PE")["law_table"] if r["applies"] == "ask"))
LAW = {"question": LAW_Q, "answer": "No"}

DESC = "A routine case review of Program B cases in Region 2 is needed for the spring quarter."


class Fake:
    """Returns queued replies in order and records each prompt."""

    def __init__(self, *replies):
        self.replies, self.prompts, self.checked = list(replies), [], []

    def generate(self, system, user, max_tokens=2000):
        self.prompts.append(user)
        reply = self.replies.pop(0)
        return reply if isinstance(reply, str) else json.dumps(reply)

    def check_input(self, text):
        self.checked.append(text)

    def read_source(self, key):
        return "# Synthetic process\n\nCases are selected from the caseload."


def reply(**over):
    base = {"in_scope": True, "process": "pe_program_a", "ready": False,
            "summary": "A routine case review of Program B cases in Region 2 is requested.",
            "details": [{"name": "Region", "value": "Region 2", "quote": "Region 2"}],
            "questions": [{"text": "Which review period applies?", "why": "Sets the sample.", "choices": ["Q1", "Q2"]}]}
    base.update(over)
    return base


def payload(**over):
    base = {"division": "PE", "process": "", "program": "", "location": "", "period": "", "role": "Auditor",
            "description": DESC, "answers": [], "round": 1}
    base.update(over)
    return base


def test_questions_returned_with_valid_details():
    out = clarify.turn(payload(), Fake(reply()))
    assert out["status"] == "questions"
    assert out["process"] == "pe_program_a"
    assert [d["name"] for d in out["details"]] == ["Requested by", "Region"]
    assert out["questions"][0]["id"] == "q1"


def test_detail_with_unfound_quote_is_dropped():
    bad = reply(details=[{"name": "Count", "value": "40 cases", "quote": "forty cases"}])
    out = clarify.turn(payload(), Fake(bad))
    assert all(d["name"] != "Count" for d in out["details"])


def test_questions_capped_at_five():
    many = reply(questions=[{"text": f"Question {c} about the review?", "why": "", "choices": []} for c in "abcdefg"])
    out = clarify.turn(payload(), Fake(many))["questions"]
    assert len(out) == 5 and out[-1]["kind"] == "law" and out[-1]["text"] == LAW_Q


def test_unknown_process_from_model_uses_typed_process():
    out = clarify.turn(payload(process="pe_specialty"), Fake(reply(process="made_up")))
    assert out["process"] == "pe_specialty"


def test_no_process_at_ready_asks_which_process():
    out = clarify.turn(payload(), Fake(reply(process="made_up", ready=True, questions=[])))
    assert out["status"] == "questions"
    assert out["questions"][0]["field"] == "process"
    assert len(out["questions"][0]["choices"]) == 3


def test_no_process_after_last_round_is_422():
    with pytest.raises(RunbookError) as err:
        clarify.turn(payload(round=3), Fake(reply(process="made_up", ready=True, questions=[])))
    assert err.value.code == "NO_PROCESS"


def test_ready_returns_brief_with_typed_details_first():
    out = clarify.turn(payload(location="Region 2", period="Spring 2027", answers=[LAW]), Fake(reply(ready=True, questions=[])))
    assert out["status"] == "ready"
    brief = out["brief"]
    assert brief["process_title"].startswith("Routine Case Review of Program A")
    names = [(d["name"], d["origin"]) for d in brief["details"]]
    assert ("Location", "typed") in names and ("Review period", "typed") in names
    assert ("Region", "found") in names


def test_round_three_forces_ready():
    answers = [{"question": "Which review period applies?", "answer": "Q2"}]
    out = clarify.turn(payload(round=3, answers=answers), Fake(reply()))
    assert out["status"] == "ready"


def test_answer_quote_marks_detail_answered():
    answers = [{"question": "Which review period applies?", "answer": "The second quarter"}, LAW]
    rep = reply(ready=True, questions=[], details=[{"name": "Period", "value": "Q2", "quote": "second quarter"}])
    out = clarify.turn(payload(round=2, answers=answers), Fake(rep))
    assert ("Period", "answered") in [(d["name"], d["origin"]) for d in out["brief"]["details"]]


def test_informal_summary_is_repaired_once():
    fake = Fake(reply(summary="You need to review Program B cases."), reply())
    out = clarify.turn(payload(), fake)
    assert len(fake.prompts) == 2 and "you" in fake.prompts[1].lower()
    assert out["summary"].startswith("A routine case review")


def test_out_of_scope_is_422():
    with pytest.raises(RunbookError) as err:
        clarify.turn(payload(), Fake(reply(in_scope=False)))
    assert err.value.code == "OUT_OF_SCOPE"


@pytest.mark.parametrize("over", [{"description": "too short"}, {"division": "XX"}, {"process": "nope"},
                                  {"round": 0}, {"answers": "x"}, {"extra": 1}])
def test_bad_payload_is_400(over):
    with pytest.raises(RunbookError) as err:
        clarify.turn(payload(**over), Fake())
    assert err.value.status == 400


def test_typed_text_goes_through_input_check():
    fake = Fake(reply())
    clarify.turn(payload(), fake)
    assert DESC in fake.checked[0]


def test_detail_value_with_numbers_not_typed_is_dropped():
    answers = [{"question": "How many cases?", "answer": "Use the manual's sampling"}, LAW]
    rep = reply(ready=True, questions=[], details=[
        {"name": "Sampling", "value": "Standard sampling of 6 cases", "quote": "Use the manual's sampling"},
        {"name": "Region", "value": "Region 2", "quote": "Region 2"}])
    out = clarify.turn(payload(round=2, answers=answers), Fake(rep))
    names = [d["name"] for d in out["brief"]["details"]]
    assert "Sampling" not in names and "Region" in names


def test_detail_value_padded_beyond_its_quote_is_dropped():
    answers = [{"question": "Which cases?", "answer": "All case types"}, LAW]
    rep = reply(ready=True, questions=[], details=[
        {"name": "Case types", "value": "All case types; standard random selection per manual sampling procedure",
         "quote": "All case types"}])
    out = clarify.turn(payload(round=2, answers=answers), Fake(rep))
    assert "Case types" not in [d["name"] for d in out["brief"]["details"]]


@pytest.mark.parametrize("change, field", [
    ({"division": "NOPE"}, "division"),
    ({"process": "made_up"}, "process"),
    ({"description": "too short"}, "description"),
    ({"location": "x" * 121}, "location"),
])
def test_invalid_intake_names_the_field(change, field):
    with pytest.raises(RunbookError) as err:
        clarify.validate(payload(**change))
    assert err.value.status == 400 and err.value.field == field
