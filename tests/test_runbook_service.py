"""Tests for the runbook service routes with a fake backend (synthetic text)."""
import json

from runbook_service import budget, service

MANUAL = ("# PE > Routine\n\n## Agency draft content\n\nThe Auditor selects cases from the district caseload. "
          "The Auditor completes the Case Review Instrument for each case.")
LAW = "# State Code Ann. \u00a710-20-9\n\nThe internal auditor shall be independent of the activities audited."
META = json.dumps({"metadataAttributes": {"citation": "State Code Ann. \u00a710-20-9", "source_url": "https://example.test/x"}})

STEPS = {"prerequisites": [], "gaps": [], "steps": [
    {"title": "Case Selection", "actor": "Auditor", "timing": "", "source": "M1",
     "action": "Cases are selected from the district caseload by the Auditor.",
     "quote": "The Auditor selects cases from the district caseload.",
     "forms": [{"name": "Case Review Instrument", "completed_by": "Auditor", "known": ["Location"]}]}]}
LAWS = {"requirements": [{"step": 1, "text": "The internal auditor shall be independent of the activities audited.",
                          "source": "L1", "quote": "The internal auditor shall be independent", "pinpoint": ""}]}


class Fake:
    def __init__(self, *replies, fail_grounding=False):
        self.replies, self.calls, self.fail = list(replies), 0, fail_grounding

    def generate(self, system, user, max_tokens=2000):
        self.calls += 1
        r = self.replies.pop(0)
        return r if isinstance(r, str) else json.dumps(r)

    def check_input(self, text):
        pass

    def check_grounding(self, source, query, text):
        return {"passed": not self.fail, "summary": "grounding 0.2 < 0.7" if self.fail else "passed"}

    def read_source(self, key):
        if key.endswith(".metadata.json"):
            return META
        return LAW if key.startswith("authority/") else MANUAL

    def retrieve(self, query, division, document_type):
        return []


BRIEF = {"division": "PE", "process": "pe_program_a", "process_title": "Routine Case Review of Program A and Program B",
         "summary": "A routine case review is requested.", "description": "Review Program B cases in District 2.",
         "answers": [], "details": [{"name": "Location", "value": "District 2", "origin": "typed"}],
         "program": "", "location": "District 2", "period": "", "role": "Auditor"}


def test_form_lists_divisions_and_processes():
    status, body = service.handle("form", {}, Fake())
    assert status == 200
    pe = next(d for d in body["divisions"] if d["code"] == "PE")
    assert pe["processes"][0]["id"] == "pe_program_a"


def test_draft_builds_runbook_and_saves_run(tmp_path):
    status, body = service.handle("draft", {"brief": BRIEF}, Fake(STEPS, LAWS), runs=tmp_path)
    assert status == 200, body
    rb = body["runbook"]
    assert rb["steps"][0]["required_by"][0]["citation"] == "State Code Ann. \u00a710-20-9"
    assert "<h1>" in body["html"]
    run = tmp_path / body["run_id"]
    assert (run / "runbook.docx").exists() and (run / "run.json").exists()


def test_failed_grounding_is_flagged_not_dropped(tmp_path):
    status, body = service.handle("draft", {"brief": BRIEF}, Fake(STEPS, LAWS, fail_grounding=True), runs=tmp_path)
    assert status == 200
    assert len(body["runbook"]["steps"]) == 1
    assert body["runbook"]["quality"]["flags"]


def test_per_runbook_call_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "DRAFT_CALLS", 1)
    status, body = service.handle("draft", {"brief": BRIEF}, Fake(STEPS, LAWS), runs=tmp_path)
    assert status == 429 and body["error"]["code"] == "RUNBOOK_CALL_LIMIT"


def test_budget_exceeded_maps_to_429(tmp_path):
    class Broke(Fake):
        def generate(self, *a, **k):
            raise budget.BudgetExceeded("spend limit reached")
    status, body = service.handle("draft", {"brief": BRIEF}, Broke(), runs=tmp_path)
    assert status == 429 and body["error"]["code"] == "BUDGET_EXCEEDED"


def test_bad_brief_is_400(tmp_path):
    status, body = service.handle("draft", {"brief": {**BRIEF, "process": "nope"}}, Fake(), runs=tmp_path)
    assert status == 400
    status, _ = service.handle("draft", {"brief": {**BRIEF, "details": "x"}}, Fake(), runs=tmp_path)
    assert status == 400


def test_unknown_route_is_404():
    assert service.handle("nope", {}, Fake())[0] == 404
