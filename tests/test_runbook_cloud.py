"""Tests for the DynamoDB meter, S3 run store and Lambda handler (fakes)."""
import datetime
import io
import json

import pytest

from runbook_service import budget, handler
from runbook_service.docs import DocsTable
from runbook_service.errors import RunbookError
from runbook_service.store import S3Store
from tests.test_runbook_service import BRIEF, LAWS, STEPS, Fake

SUB = "11111111-2222-3333-4444-555555555555"
OTHER = "99999999-2222-3333-4444-555555555555"
NOW = datetime.datetime(2026, 11, 20, 15, 0, tzinfo=datetime.timezone.utc)


class FakeDynamo:
    """Enough of UpdateItem/GetItem for the meter: ADD counters and the "< :max" conditions it uses."""

    class exceptions:
        class ConditionalCheckFailedException(Exception):
            pass

    def __init__(self):
        self.items = {}

    def update_item(self, TableName, Key, UpdateExpression, ExpressionAttributeValues, ConditionExpression=None,
                    ExpressionAttributeNames=None):
        item = self.items.setdefault(Key["pk"]["S"], {})
        vals = {k: int(v["N"]) for k, v in ExpressionAttributeValues.items()}
        if ConditionExpression:
            counter = ExpressionAttributeNames["#c"]
            if item.get(counter, 0) >= vals[":max"] or (":usd" in vals and item.get("usd_micro", 0) >= vals[":usd"]):
                raise self.exceptions.ConditionalCheckFailedException()
            item[counter] = item.get(counter, 0) + vals[":n"]
            item.setdefault("expires", vals[":exp"])
        else:
            for name, key in (("input_tokens", ":i"), ("output_tokens", ":o"), ("usd_micro", ":u")):
                item[name] = item.get(name, 0) + vals[key]

    def get_item(self, TableName, Key):
        item = self.items.get(Key["pk"]["S"])
        return {"Item": {k: {"N": str(v)} for k, v in item.items()}} if item else {}


class FakeDocsDynamo:
    """Items keyed by (pk, sk); transactions with the two conditions DocsTable uses, all or nothing."""

    class exceptions:
        class TransactionCanceledException(Exception):
            pass

    def __init__(self):
        self.items = {}

    def _key(self, item):
        return item["pk"]["S"], item["sk"]["S"]

    def transact_write_items(self, TransactItems):
        staged = dict(self.items)
        for op in TransactItems:
            if "Put" in op:
                key = self._key(op["Put"]["Item"])
                if key in staged:
                    raise self.exceptions.TransactionCanceledException()
                staged[key] = op["Put"]["Item"]
            else:
                u = op["Update"]
                key = self._key(u["Key"])
                vals = u["ExpressionAttributeValues"]
                item = dict(staged.get(key) or {})
                if not item or item["current_version"]["N"] != vals[":base"]["N"]:
                    raise self.exceptions.TransactionCanceledException()
                item.update(current_version=vals[":new"], review_status=vals[":st"], updated=vals[":t"],
                            updated_by=vals[":by"])
                staged[key] = item
        self.items = staged

    def get_item(self, TableName, Key, ConsistentRead=False):
        item = self.items.get(self._key(Key))
        return {"Item": item} if item else {}

    def query(self, TableName, KeyConditionExpression, ExpressionAttributeValues, ExclusiveStartKey=None):
        pk, prefix = ExpressionAttributeValues[":pk"]["S"], ExpressionAttributeValues[":sk"]["S"]
        return {"Items": [v for (p, sk), v in sorted(self.items.items()) if p == pk and sk.startswith(prefix)]}


class FakeS3:
    class exceptions:
        class NoSuchKey(Exception):
            pass

    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, ContentType, ServerSideEncryption):
        self.objects[Key] = (Body, ContentType)

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise self.exceptions.NoSuchKey()
        return {"Body": io.BytesIO(self.objects[Key][0])}

    def generate_presigned_url(self, op, ExpiresIn, Params):
        return f"https://s3.test/{Params['Key']}?expires={ExpiresIn}"


class FakeLambda:
    def __init__(self):
        self.invoked = []

    def invoke(self, FunctionName, InvocationType, Payload):
        self.invoked.append((FunctionName, InvocationType, json.loads(Payload)))


class Deps:
    def __init__(self, backend, limits=None, user_limits=None):
        self.meter = budget.DynamoMeter(FakeDynamo(), "t", limits, user_limits, now=lambda: NOW)
        self.backend, self.store = backend, S3Store(FakeS3(), "bucket")
        self.docs = DocsTable(FakeDocsDynamo(), "docs")
        self.lambda_client, self.function_name, self.client_id = FakeLambda(), "fn", "client-1"


def event(route, body, sub=SUB, client="client-1", token_use="access"):
    claims = {"sub": sub, "client_id": client, "token_use": token_use, "username": "tester"}
    return {"routeKey": route, "body": json.dumps(body),
            "requestContext": {"authorizer": {"jwt": {"claims": claims}}}}


def call(d, route, body, **kw):
    out = handler.api(event(route, body, **kw), d)
    return out["statusCode"], json.loads(out["body"])


def test_meter_refuses_at_the_monthly_call_limit():
    m = budget.DynamoMeter(FakeDynamo(), "t", {"usd": 50, "model_calls": 2, "guardrail_calls": 5}, now=lambda: NOW)
    m.reserve_model()
    m.reserve_model()
    with pytest.raises(budget.BudgetExceeded):
        m.reserve_model()


def test_meter_refuses_once_spend_reaches_the_limit_and_reports_totals():
    m = budget.DynamoMeter(FakeDynamo(), "t", {"usd": 1.0, "model_calls": 100, "guardrail_calls": 5}, now=lambda: NOW)
    m.reserve_model()
    m.record_model(100000, 50000)  # 0.33 + 0.825 = 1.155 usd
    assert m.totals()["usd"] == pytest.approx(1.155)
    with pytest.raises(budget.BudgetExceeded):
        m.reserve_model()


def test_meter_daily_user_limit_is_per_user():
    m = budget.DynamoMeter(FakeDynamo(), "t", user_limits={"draft": 1, "turn": 5}, now=lambda: NOW)
    m.reserve_user(SUB, "draft")
    with pytest.raises(budget.BudgetExceeded):
        m.reserve_user(SUB, "draft")
    m.reserve_user(OTHER, "draft")


def test_store_rejects_bad_ids_and_round_trips_json():
    s = S3Store(FakeS3(), "b")
    with pytest.raises(RunbookError):
        s.key(SUB, "../../etc", "status.json")
    with pytest.raises(RunbookError):
        s.key("not-a-sub", "20261120T150000-abcdef", "status.json")
    s.put(SUB, "20261120T150000-abcdef", "status.json", {"status": "running"})
    assert s.get_json(SUB, "20261120T150000-abcdef", "status.json") == {"status": "running"}
    assert s.get_json(OTHER, "20261120T150000-abcdef", "status.json") is None


def test_requests_without_a_valid_access_token_are_401():
    d = Deps(Fake())
    assert call(d, "POST /runbook/form", {}, token_use="id")[0] == 401
    assert call(d, "POST /runbook/form", {}, client="other")[0] == 401


def test_form_and_unknown_route():
    d = Deps(Fake())
    status, body = call(d, "POST /runbook/form", {})
    assert status == 200 and body["divisions"]
    assert call(d, "GET /runbook/form", {})[0] == 404


def test_draft_starts_a_background_job_and_status_reports_running(monkeypatch):
    monkeypatch.setattr(handler, "_now", lambda: NOW)
    d = Deps(Fake())
    status, body = call(d, "POST /runbook/draft", {"brief": BRIEF})
    assert status == 202 and body["status"] == "running"
    run_id = body["run_id"]
    assert d.lambda_client.invoked == [("fn", "Event", {"runbook_job": {"sub": SUB, "run_id": run_id}})]
    status, body = call(d, "POST /runbook/status", {"run_id": run_id})
    assert status == 200 and body["status"] == "running"
    assert call(d, "POST /runbook/status", {"run_id": run_id}, sub=OTHER)[0] == 404


def test_worker_saves_the_runbook_and_status_returns_it(monkeypatch):
    monkeypatch.setattr(handler, "_now", lambda: NOW)
    d = Deps(Fake(STEPS, LAWS))
    run_id = call(d, "POST /runbook/draft", {"brief": BRIEF})[1]["run_id"]
    state = handler.worker({"sub": SUB, "run_id": run_id}, d)
    assert state["status"] == "done"
    status, body = call(d, "POST /runbook/status", {"run_id": run_id})
    assert body["status"] == "done" and "<h1>" in body["html"]
    assert body["runbook"]["steps"][0]["required_by"]
    assert body["download_url"].endswith("runbook.docx?expires=900")


def test_worker_failure_is_saved_as_a_safe_error(monkeypatch):
    monkeypatch.setattr(handler, "_now", lambda: NOW)
    d = Deps(Fake("not json", "still not json"))
    run_id = call(d, "POST /runbook/draft", {"brief": BRIEF})[1]["run_id"]
    assert handler.worker({"sub": SUB, "run_id": run_id}, d)["status"] == "failed"
    body = call(d, "POST /runbook/status", {"run_id": run_id})[1]
    assert body["status"] == "failed" and body["error"]["code"]


def test_a_run_left_running_too_long_reports_failed(monkeypatch):
    monkeypatch.setattr(handler, "_now", lambda: NOW)
    d = Deps(Fake())
    run_id = call(d, "POST /runbook/draft", {"brief": BRIEF})[1]["run_id"]
    monkeypatch.setattr(handler, "_now", lambda: NOW + datetime.timedelta(minutes=11))
    body = call(d, "POST /runbook/status", {"run_id": run_id})[1]
    assert body["status"] == "failed" and body["error"]["code"] == "RUN_TIMED_OUT"


def test_daily_draft_limit_is_429_and_starts_nothing(monkeypatch):
    monkeypatch.setattr(handler, "_now", lambda: NOW)
    d = Deps(Fake(), user_limits={"draft": 1, "turn": 5})
    assert call(d, "POST /runbook/draft", {"brief": BRIEF})[0] == 202
    status, body = call(d, "POST /runbook/draft", {"brief": BRIEF})
    assert status == 429 and body["error"]["code"] == "LIMIT_REACHED"
    assert len(d.lambda_client.invoked) == 1


def test_bad_brief_and_bad_json_are_400():
    d = Deps(Fake())
    assert call(d, "POST /runbook/draft", {"brief": {**BRIEF, "process": "nope"}})[0] == 400
    ev = event("POST /runbook/turn", {})
    ev["body"] = "{not json"
    assert handler.api(ev, d)["statusCode"] == 400


def finished_run(monkeypatch):
    monkeypatch.setattr(handler, "_now", lambda: NOW)
    d = Deps(Fake(STEPS, LAWS))
    run_id = call(d, "POST /runbook/draft", {"brief": BRIEF})[1]["run_id"]
    assert handler.worker({"sub": SUB, "run_id": run_id}, d)["status"] == "done"
    return d, run_id


def test_a_finished_run_is_version_1_draft_and_listed(monkeypatch):
    d, run_id = finished_run(monkeypatch)
    body = call(d, "POST /runbook/status", {"run_id": run_id})[1]
    assert body["version"] == 1 and body["review_status"] == "draft" and body["saved_by"] == "tester"
    assert body["runbook"]["steps"][0]["id"] == "s1" and body["editable"]["locked"] is False
    assert "Version 1" in body["html"]
    listed = call(d, "POST /runbook/list", {})[1]["runbooks"]
    assert [r["run_id"] for r in listed] == [run_id] and listed[0]["current_version"] == 1
    assert call(d, "POST /runbook/list", {}, sub=OTHER)[1]["runbooks"] == []


def test_save_an_edit_then_history_and_both_versions_stay_readable(monkeypatch):
    d, run_id = finished_run(monkeypatch)
    rb = call(d, "POST /runbook/get", {"run_id": run_id})[1]["runbook"]
    steps = rb["steps"] + [{"title": "Closing Summary", "action": "A closing summary is sent to the Director."}]
    steps[0]["action"] = "Cases are selected at random from the District 2 caseload by the Auditor."
    status, body = call(d, "POST /runbook/save", {"run_id": run_id, "base_version": 1, "runbook": {"steps": steps},
                                                  "note": "Sampling clarified."})
    assert status == 200, body
    assert body["version"] == 2 and body["changes"] == ["Step 1 edited (action)", "Step 2 added"]
    assert "Edited by staff" in body["html"] and "Added by staff" in body["html"]
    assert "/v0002-" in body["download_url"] and body["download_url"].endswith("runbook.docx?expires=900")
    first = call(d, "POST /runbook/get", {"run_id": run_id, "version": 1})[1]
    assert first["runbook"]["steps"][0]["edited"] is False and first["editable"]["locked"] is True
    hist = call(d, "POST /runbook/history", {"run_id": run_id})[1]
    assert [v["version"] for v in hist["versions"]] == [1, 2]
    assert hist["versions"][1]["note"] == "Sampling clarified." and hist["versions"][1]["saved_by"] == "tester"


def test_a_stale_base_version_is_a_conflict_and_writes_nothing(monkeypatch):
    d, run_id = finished_run(monkeypatch)
    ok = call(d, "POST /runbook/save", {"run_id": run_id, "base_version": 1, "review_status": "reviewed"})
    assert ok[0] == 200 and ok[1]["changes"] == ["Status set to reviewed"]
    status, body = call(d, "POST /runbook/save", {"run_id": run_id, "base_version": 1, "review_status": "final"})
    assert status == 409 and body["error"]["code"] == "VERSION_CONFLICT"
    assert call(d, "POST /runbook/history", {"run_id": run_id})[1]["current_version"] == 2


def test_two_saves_racing_from_one_base_keep_one(monkeypatch):
    d, run_id = finished_run(monkeypatch)
    v = {"version": 2, "folder": "v0002-aaaaaa/", "saved": "t", "saved_by": "a", "review_status": "reviewed",
         "changes": ["x"], "note": ""}
    d.docs.save(SUB, run_id, 1, v)
    with pytest.raises(RunbookError) as err:
        d.docs.save(SUB, run_id, 1, {**v, "folder": "v0002-bbbbbb/", "saved_by": "b"})
    assert err.value.status == 409
    assert d.docs.version(SUB, run_id, 2)["folder"] == "v0002-aaaaaa/"


def test_final_runbooks_are_locked_until_set_back_to_draft(monkeypatch):
    d, run_id = finished_run(monkeypatch)
    assert call(d, "POST /runbook/save", {"run_id": run_id, "base_version": 1, "review_status": "final"})[0] == 200
    rb = call(d, "POST /runbook/get", {"run_id": run_id})[1]
    assert rb["editable"]["locked"] is True
    status, body = call(d, "POST /runbook/save", {"run_id": run_id, "base_version": 2,
                                                  "runbook": {"purpose": "A changed purpose is stated."}})
    assert status == 400 and body["error"]["code"] == "RUNBOOK_FINAL"
    assert call(d, "POST /runbook/save", {"run_id": run_id, "base_version": 2, "review_status": "draft"})[0] == 200
    assert call(d, "POST /runbook/save", {"run_id": run_id, "base_version": 3,
                                          "runbook": {"purpose": "A changed purpose is stated."}})[0] == 200


def test_save_refusals_carry_the_field(monkeypatch):
    d, run_id = finished_run(monkeypatch)
    rb = call(d, "POST /runbook/get", {"run_id": run_id})[1]["runbook"]
    rb["steps"][0]["required_by"][0]["quote"] = "changed"
    status, body = call(d, "POST /runbook/save", {"run_id": run_id, "base_version": 1, "runbook": {"steps": rb["steps"]}})
    assert status == 400 and body["error"] == {"code": "READ_ONLY_FIELD", "field": "steps[0].required_by[0].quote",
                                               "message": body["error"]["message"]}
    status, body = call(d, "POST /runbook/save", {"run_id": run_id, "base_version": 1,
                                                  "runbook": {"purpose": "We review cases."}})
    assert body["error"]["code"] == "INFORMAL_TEXT" and body["error"]["field"] == "purpose"
    status, body = call(d, "POST /runbook/save", {"run_id": run_id, "base_version": 1})
    assert status == 400 and body["error"]["code"] == "NO_CHANGES"
    assert call(d, "POST /runbook/get", {"run_id": run_id, "version": 5})[0] == 400
    assert call(d, "POST /runbook/get", {"run_id": run_id}, sub=OTHER)[0] == 404


def test_a_run_from_before_records_gets_a_record_on_first_open(monkeypatch):
    d, run_id = finished_run(monkeypatch)
    d.docs.client.items.clear()
    body = call(d, "POST /runbook/get", {"run_id": run_id})[1]
    assert body["version"] == 1 and body["review_status"] == "draft"
    assert call(d, "POST /runbook/list", {})[1]["runbooks"][0]["run_id"] == run_id


def test_daily_save_limit(monkeypatch):
    d, run_id = finished_run(monkeypatch)
    d.meter.user_limits["save"] = 1
    assert call(d, "POST /runbook/save", {"run_id": run_id, "base_version": 1, "review_status": "reviewed"})[0] == 200
    assert call(d, "POST /runbook/save", {"run_id": run_id, "base_version": 2, "review_status": "final"})[0] == 429
