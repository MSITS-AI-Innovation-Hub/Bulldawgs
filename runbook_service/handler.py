"""Lambda entry point for the runbook API and background worker."""
import base64
import datetime
import json
import logging
import os
from functools import lru_cache

from runbook_service import budget, clarify, editing, service
from runbook_service.docs import STATUS_LABELS, DocsTable
from runbook_service.errors import RunbookError
from runbook_service.model import Capped
from runbook_service.store import DOCX, STALE_SECONDS, S3Store, new_run_id, version_folder

log = logging.getLogger("runbook_service")
log.setLevel(logging.INFO)

ROUTES = {f"POST /runbook/{r}": r for r in ("form", "turn", "draft", "status", "list", "get", "save", "history")}
MAX_BODY = 16384
MAX_SAVE_BODY = 131072


class Deps:
    """The AWS clients one invocation uses; replaced by fakes in tests."""

    def __init__(self, env):
        import boto3
        session = boto3.Session()
        self.meter = budget.DynamoMeter(session.client("dynamodb"), env["USAGE_TABLE"])
        from runbook_service.aws import AWSBackend
        self.backend = AWSBackend.from_env(self.meter, env)
        self.store = S3Store(session.client("s3"), env["CONTENT_BUCKET"])
        self.docs = DocsTable(session.client("dynamodb"), env["DOCS_TABLE"])
        self.lambda_client = session.client("lambda")
        self.function_name = env["AWS_LAMBDA_FUNCTION_NAME"]
        self.client_id = env["COGNITO_CLIENT_ID"]


@lru_cache(maxsize=1)
def deps():
    return Deps(os.environ)


def reply(status, payload):
    return {"statusCode": status, "headers": {"content-type": "application/json", "cache-control": "no-store"},
            "body": json.dumps(payload, ensure_ascii=False)}


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _claims(event, client_id):
    """The verified token's claims; API Gateway checked the signature, this checks token type and client."""
    claims = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})
    if claims.get("token_use") != "access" or claims.get("client_id") != client_id or not claims.get("sub"):
        raise RunbookError(401, "UNAUTHORIZED", "A valid sign-in access token is required.")
    return claims


def _body(event, limit=MAX_BODY):
    body = event.get("body") or "{}"
    if not isinstance(body, str) or len(body) > limit * 2:
        raise RunbookError(400, "INVALID_REQUEST", "Request body is too large.")
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body, validate=True).decode("utf-8")
    if len(body.encode("utf-8")) > limit:
        raise RunbookError(400, "INVALID_REQUEST", "Request body is too large.")
    data = json.loads(body)
    if not isinstance(data, dict):
        raise RunbookError(400, "INVALID_REQUEST", "Send a JSON object.")
    return data


def _start(sub, payload, d, username=""):
    """Check the brief, count the draft, save the job, start the worker. outputs: (202, body)."""
    brief = service.validate_brief(payload.get("brief"))
    d.backend.check_input("\n".join([brief["summary"], *[x["value"] for x in brief["details"]]]))
    d.meter.reserve_user(sub, "draft")
    run_id = new_run_id(_now())
    d.store.put(sub, run_id, "job.json", {"brief": brief, "username": username})
    d.store.put(sub, run_id, "status.json", {"status": "running", "created": _now().isoformat()})
    d.lambda_client.invoke(FunctionName=d.function_name, InvocationType="Event",
                           Payload=json.dumps({"runbook_job": {"sub": sub, "run_id": run_id}}).encode())
    log.info("[RUNBOOK] started run %s", run_id)
    return 202, {"run_id": run_id, "status": "running", "draft": True}


def _status(sub, payload, d):
    """Report one run of this user; when done, the current version. outputs: (200, body)."""
    run_id = payload.get("run_id")
    state = d.store.get_json(sub, run_id, "status.json")
    if state is None:
        raise RunbookError(404, "RUN_NOT_FOUND", "No runbook with that id was found for this sign-in.")
    if state["status"] == "running":
        age = (_now() - datetime.datetime.fromisoformat(state["created"])).total_seconds()
        if age > STALE_SECONDS:
            state = {"status": "failed", "error": {"code": "RUN_TIMED_OUT",
                                                   "message": "The runbook could not be finished. Start it again."}}
    body = {"run_id": run_id, "status": state["status"], "draft": True}
    if state["status"] == "failed":
        body["error"] = state.get("error")
    if state["status"] == "done":
        record = _record(sub, run_id, d)
        body.update(_version_body(sub, run_id, record, record["current_version"], d))
    return 200, body


def _version_one(username):
    return {"version": 1, "folder": "", "saved": _now().isoformat(), "saved_by": username or "generator",
            "review_status": "draft", "changes": ["Generated"], "note": ""}


def _record(sub, run_id, d):
    """The runbook record; created on first use for a finished run made before records existed."""
    record = d.docs.get(sub, run_id)
    if record is None:
        state = d.store.get_json(sub, run_id, "status.json")
        if not state or state.get("status") != "done":
            raise RunbookError(404, "RUN_NOT_FOUND", "No finished runbook with that id was found for this sign-in.")
        job = d.store.get_json(sub, run_id, "job.json") or {}
        rb = d.store.get_json(sub, run_id, "runbook.json")
        brief = job.get("brief", {})
        d.docs.create(sub, run_id, {"title": rb["title"], "division": brief.get("division", ""),
                                    "process": brief.get("process", ""), "created": state.get("finished", _now().isoformat())},
                      _version_one(job.get("username", "")))
        record = d.docs.get(sub, run_id)
    return record


def _version_body(sub, run_id, record, number, d):
    """One version as the API returns it: runbook, html, Word link, status and what may be edited."""
    if not isinstance(number, int) or isinstance(number, bool) or not 1 <= number <= record["current_version"]:
        raise RunbookError(400, "INVALID_VERSION", f"Choose a version from 1 to {record['current_version']}.")
    meta = d.docs.version(sub, run_id, number) or _version_one("")
    folder = meta["folder"]
    rb = editing.ensure_ids(d.store.get_json(sub, run_id, folder + "runbook.json"))
    locked = record["review_status"] == "final" or number != record["current_version"]
    return {"run_id": run_id, "version": number, "current_version": record["current_version"],
            "review_status": meta["review_status"], "saved": meta["saved"], "saved_by": meta["saved_by"],
            "runbook": rb, "html": d.store.get_text(sub, run_id, folder + "runbook.html"),
            "download_url": d.store.download_url(sub, run_id, folder, number),
            "editable": {**editing.EDITABLE, "locked": locked}, "draft": True}


def _list(sub, payload, d):
    runs = [{k: r.get(k) for k in ("run_id", "title", "division", "process", "review_status", "current_version",
                                   "created", "updated")} for r in d.docs.list(sub)]
    return 200, {"runbooks": runs, "draft": True}


def _get(sub, payload, d):
    record = _record(sub, payload.get("run_id"), d)
    return 200, _version_body(sub, payload["run_id"], record, payload.get("version", record["current_version"]), d)


def _history(sub, payload, d):
    record = _record(sub, payload.get("run_id"), d)
    versions = [{k: v.get(k) for k in ("version", "saved", "saved_by", "review_status", "changes", "note")}
                for v in d.docs.history(sub, payload["run_id"])]
    return 200, {"run_id": payload["run_id"], "current_version": record["current_version"],
                 "review_status": record["review_status"], "versions": versions, "draft": True}


def _save(sub, payload, d, username):
    """Save staff edits and/or a review status as a new version. outputs: (200, body with changes)."""
    run_id = payload.get("run_id")
    extra = set(payload) - {"run_id", "base_version", "runbook", "review_status", "note"}
    if extra:
        raise RunbookError(400, "INVALID_REQUEST", f"Unknown field {sorted(extra)[0]}.", sorted(extra)[0])
    record = _record(sub, run_id, d)
    base = payload.get("base_version")
    if not isinstance(base, int) or isinstance(base, bool):
        raise RunbookError(400, "INVALID_VERSION", "Send base_version, the version the edit started from.", "base_version")
    if base != record["current_version"]:
        raise RunbookError(409, "VERSION_CONFLICT", "This runbook was saved again since this copy was opened. "
                                                    "Reload the latest version and make the change again.")
    status = payload.get("review_status") or record["review_status"]
    if status not in editing.REVIEW_STATUSES:
        raise RunbookError(400, "INVALID_FIELD", "review_status must be draft, reviewed or final.", "review_status")
    if "runbook" in payload and record["review_status"] == "final":
        raise RunbookError(400, "RUNBOOK_FINAL", "This runbook is final. Set it back to draft before editing.", "runbook")
    note = editing._text(payload.get("note", ""), "note", 300)
    d.meter.reserve_user(sub, "save")
    meta = d.docs.version(sub, run_id, base) or _version_one("")
    base_rb = d.store.get_json(sub, run_id, meta["folder"] + "runbook.json")
    if "runbook" in payload:
        rb, changes = editing.apply(base_rb, payload["runbook"])
    else:
        rb, changes = editing.ensure_ids(base_rb), []
    if status != record["review_status"]:
        changes.append(f"Status set to {STATUS_LABELS[status].lower()}")
    if not changes:
        raise RunbookError(400, "NO_CHANGES", "Nothing changed, so no new version was saved.")
    number = base + 1
    version = {"version": number, "folder": version_folder(number), "saved": _now().isoformat(),
               "saved_by": username or "unknown", "review_status": status, "changes": changes, "note": note}
    rb["version"] = {k: version[k] for k in ("version", "saved", "saved_by", "review_status")}
    page, data = service.render_files(rb)
    folder = version["folder"]
    d.store.put(sub, run_id, folder + "runbook.json", rb)
    d.store.put(sub, run_id, folder + "runbook.html", page, content_type="text/html; charset=utf-8")
    d.store.put(sub, run_id, folder + "runbook.docx", data, content_type=DOCX)
    d.docs.save(sub, run_id, base, version)
    log.info("[RUNBOOK] run %s saved version %d (%d changes)", run_id, number, len(changes))
    record = {**record, "current_version": number, "review_status": status}
    return 200, {**_version_body(sub, run_id, record, number, d), "changes": changes}


def api(event, d):
    """Handle one API Gateway request. outputs: the Lambda proxy response dict."""
    try:
        claims = _claims(event, d.client_id)
        route = ROUTES.get(event.get("routeKey"))
        if route is None:
            raise RunbookError(404, "NOT_FOUND", "Unknown route.")
        payload = _body(event, MAX_SAVE_BODY if route == "save" else MAX_BODY)
        sub, username = claims["sub"], str(claims.get("username", ""))[:128]
        if route == "form":
            status, body = service.handle("form", payload, d.backend)
        elif route == "turn":
            d.meter.reserve_user(sub, "turn")
            status, body = 200, clarify.turn(payload, Capped(d.backend, service.TURN_CALLS))
        elif route == "draft":
            status, body = _start(sub, payload, d, username)
        elif route == "save":
            status, body = _save(sub, payload, d, username)
        else:
            status, body = {"status": _status, "list": _list, "get": _get, "history": _history}[route](sub, payload, d)
        return reply(status, body)
    except RunbookError as err:
        error = {"code": err.code, "message": err.message}
        if err.field:
            error["field"] = err.field
        return reply(err.status, {"error": error, "draft": True})
    except budget.BudgetExceeded as err:
        log.warning("[BUDGET] refused: %s", err)
        return reply(429, {"error": {"code": "LIMIT_REACHED", "message": f"Usage limit: {err}. Try again later."},
                           "draft": True})
    except (ValueError, UnicodeError):
        return reply(400, {"error": {"code": "INVALID_JSON", "message": "Provide a valid JSON request."}})
    except Exception as err:  # noqa: BLE001
        log.warning(json.dumps({"event": "runbook_error", "exception": type(err).__name__}))
        return reply(503, {"error": {"code": "AWS_UNAVAILABLE",
                                     "message": "A required AWS service is unavailable. Try later."}, "draft": True})


def worker(job, d):
    """Draft one queued run and save the results; a failure is saved as a safe error."""
    sub, run_id = job.get("sub"), job.get("run_id")
    state = None
    try:
        job = d.store.get_json(sub, run_id, "job.json")
        brief = job["brief"]
        out = service.build(brief, d.backend)
        rb = out["runbook"]
        first = _version_one(job.get("username", ""))
        rb["version"] = {k: first[k] for k in ("version", "saved", "saved_by", "review_status")}
        page, data = service.render_files(rb)
        d.store.put(sub, run_id, "runbook.docx", data, content_type=DOCX)
        d.store.put(sub, run_id, "runbook.html", page, content_type="text/html; charset=utf-8")
        d.store.put(sub, run_id, "runbook.json", rb)
        d.store.put(sub, run_id, "run.json", out["record"])
        d.docs.create(sub, run_id, {"title": rb["title"], "division": brief["division"], "process": brief["process"],
                                    "created": first["saved"]}, first)
        state = {"status": "done", "finished": _now().isoformat()}
    except RunbookError as err:
        state = {"status": "failed", "error": {"code": err.code, "message": err.message}}
    except budget.BudgetExceeded as err:
        state = {"status": "failed", "error": {"code": "LIMIT_REACHED", "message": f"Usage limit: {err}."}}
    except Exception as err:  # noqa: BLE001
        log.warning(json.dumps({"event": "runbook_worker_error", "exception": type(err).__name__}))
        state = {"status": "failed", "error": {"code": "DRAFT_FAILED",
                                               "message": "The runbook could not be finished. Start it again."}}
    d.store.put(sub, run_id, "status.json", state)
    log.info("[RUNBOOK] run %s %s", run_id, state["status"])
    return state


def handler(event, context):
    """Lambda entry: a worker job when the event carries runbook_job, otherwise an API request."""
    if isinstance(event, dict) and "runbook_job" in event and "requestContext" not in event:
        return worker(event["runbook_job"], deps())
    return api(event, deps())
