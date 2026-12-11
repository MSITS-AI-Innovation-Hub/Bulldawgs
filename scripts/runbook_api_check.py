"""End-to-end check of the deployed runbook API with one synthetic request."""
import argparse
import datetime
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
# From the bedrock-dev "chat" output; see .env.example.
USER_POOL = os.environ.get("VITE_COGNITO_USER_POOL_ID", "")
CLIENT_ID = os.environ.get("VITE_COGNITO_CLIENT_ID", "")
REQUEST = {"division": "PE", "process": "pe_program_a", "program": "Program A",
           "location": "District 2", "period": "July to September 2026", "role": "Program Auditor",
           "description": "A routine case review of closed Program A cases in District 2 is needed for the quarter. "
                          "The review is for the Director of Program Evaluation."}
POLL_SECONDS, POLL_LIMIT = 4, 420


def post(base, route, body, token=None):
    """POST json to the API. outputs: (status, parsed body, seconds)."""
    headers = {"content-type": "application/json"}
    if token:
        headers["authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"{base}/runbook/{route}", data=json.dumps(body).encode(), headers=headers, method="POST")
    start = time.time()
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.status, json.loads(r.read() or b"{}"), round(time.time() - start, 1)
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, json.loads(raw) if raw.startswith(b"{") else {"raw": raw[:200].decode(errors="replace")}, round(time.time() - start, 1)


def run(base, token, log):
    """The scripted flow; appends one entry per call to log. outputs: the final status body."""
    status, body, secs = post(base, "form", {})
    log.append({"call": "form without token", "status": status, "seconds": secs})
    assert status == 401, "a call without a token must be refused"
    status, body, secs = post(base, "form", {}, token)
    log.append({"call": "form", "status": status, "seconds": secs, "divisions": len(body.get("divisions", []))})
    assert status == 200, body
    payload, answers = dict(REQUEST), []
    for rnd in (1, 2, 3):
        status, body, secs = post(base, "turn", {**payload, "round": rnd, "answers": answers}, token)
        log.append({"call": f"turn {rnd}", "status": status, "seconds": secs, "result": body.get("status"),
                    "questions": len(body.get("questions", [])), "error": body.get("error", {}).get("code")})
        assert status == 200, body
        if body["status"] == "ready":
            brief = body["brief"]
            break
        answers = answers + [{"question": q["text"], "answer": "Closed cases only" if "case" in q["text"].lower() else ""}
                             for q in body["questions"]]
    status, body, secs = post(base, "draft", {"brief": brief}, token)
    log.append({"call": "draft", "status": status, "seconds": secs, "error": body.get("error", {}).get("code")})
    assert status == 202, body
    run_id, start = body["run_id"], time.time()
    while time.time() - start < POLL_LIMIT:
        time.sleep(POLL_SECONDS)
        status, body, secs = post(base, "status", {"run_id": run_id}, token)
        if body.get("status") != "running":
            break
    log.append({"call": "status", "status": status, "result": body.get("status"), "run_id": run_id,
                "draft_seconds": round(time.time() - start), "error": body.get("error")})
    if body.get("status") == "done":
        with urllib.request.urlopen(body["download_url"], timeout=30) as r:
            data = r.read()
        rb = body["runbook"]
        log.append({"call": "download", "bytes": len(data), "is_docx": data[:2] == b"PK",
                    "steps": len(rb["steps"]), "law_only": rb["quality"]["law_only_steps"],
                    "requirements": sum(len(s["required_by"]) for s in rb["steps"]), "flags": len(rb["quality"]["flags"])})
        edit(base, token, run_id, log)
    return body


def check(log, name, ok, **info):
    """Record one editing check; stop the run when it fails."""
    log.append({"call": name, "ok": bool(ok), **info})
    assert ok, f"{name} failed: {info}"


def edit(base, token, run_id, log):
    """Exercise the editing routes on the finished run."""
    import io
    status, v1, _ = post(base, "get", {"run_id": run_id}, token)
    check(log, "get version 1", status == 200 and v1["version"] == 1 and v1["review_status"] == "draft",
          status=status, steps=len(v1.get("runbook", {}).get("steps", [])))
    rb = v1["runbook"]
    steps = [dict(s) for s in rb["steps"]]
    first_manual = next(i for i, s in enumerate(steps) if not s["law_only"])
    steps[first_manual]["action"] = steps[first_manual]["action"] + " The selection is recorded in the review file."
    steps.insert(first_manual + 1, {"title": "Confirmation of the Sample", "actor": "Program Auditor",
                                    "action": "The selected sample is confirmed with the Director before review."})
    with_req = next((i for i, s in enumerate(steps) if s.get("required_by")), None)
    if with_req is not None:
        steps[with_req]["required_by"] = [dict(r) for r in steps[with_req]["required_by"]]
        steps[with_req]["required_by"][0]["note"] = "Access is arranged with the program office in advance."

    bad = [dict(s) for s in steps]
    bad[first_manual]["action"] = "You select the cases."
    status, body, _ = post(base, "save", {"run_id": run_id, "base_version": 1, "runbook": {"steps": bad}}, token)
    check(log, "informal text refused", status == 400 and body["error"]["code"] == "INFORMAL_TEXT",
          status=status, field=body.get("error", {}).get("field"))
    if with_req is not None:
        bad = [dict(s) for s in steps]
        bad[with_req]["required_by"] = [dict(r) for r in bad[with_req]["required_by"]]
        bad[with_req]["required_by"][0]["quote"] = "edited quote"
        status, body, _ = post(base, "save", {"run_id": run_id, "base_version": 1, "runbook": {"steps": bad}}, token)
        check(log, "law quote edit refused", status == 400 and body["error"]["code"] == "READ_ONLY_FIELD",
              status=status, field=body.get("error", {}).get("field"))

    status, v2, secs = post(base, "save", {"run_id": run_id, "base_version": 1, "runbook": {"steps": steps},
                                          "note": "Sample confirmation added."}, token)
    check(log, "save edit as version 2", status == 200 and v2["version"] == 2, status=status, seconds=secs,
          changes=v2.get("changes"))
    status, body, _ = post(base, "save", {"run_id": run_id, "base_version": 1, "review_status": "reviewed"}, token)
    check(log, "stale base refused", status == 409 and body["error"]["code"] == "VERSION_CONFLICT", status=status)

    with urllib.request.urlopen(v2["download_url"], timeout=30) as r:
        data, disposition = r.read(), r.headers.get("Content-Disposition", "")
    import docx
    text = "\n".join(p.text for p in docx.Document(io.BytesIO(data)).paragraphs)
    check(log, "version 2 Word file", "Edited by staff" in text and "Added by staff" in text
          and "Version 2, saved" in text and "-v2.docx" in disposition,
          bytes=len(data), staff_note="Staff note:" in text)

    status, v3, _ = post(base, "save", {"run_id": run_id, "base_version": 2, "review_status": "reviewed"}, token)
    check(log, "mark reviewed", status == 200 and v3["version"] == 3 and v3["review_status"] == "reviewed", status=status)
    status, v4, _ = post(base, "save", {"run_id": run_id, "base_version": 3, "review_status": "final"}, token)
    check(log, "mark final", status == 200 and v4["editable"]["locked"] is True, status=status)
    status, body, _ = post(base, "save", {"run_id": run_id, "base_version": 4,
                                          "runbook": {"purpose": v4["runbook"]["purpose"] + " It is revised."}}, token)
    check(log, "final runbook locked", status == 400 and body["error"]["code"] == "RUNBOOK_FINAL", status=status)

    status, hist, _ = post(base, "history", {"run_id": run_id}, token)
    check(log, "history", status == 200 and [v["version"] for v in hist["versions"]] == [1, 2, 3, 4],
          versions=[(v["version"], v["review_status"], v["changes"]) for v in hist.get("versions", [])])
    status, listed, _ = post(base, "list", {}, token)
    check(log, "list", status == 200 and listed["runbooks"][0]["run_id"] == run_id
          and listed["runbooks"][0]["current_version"] == 4, status=status)
    status, again, _ = post(base, "get", {"run_id": run_id, "version": 1}, token)
    check(log, "version 1 unchanged", status == 200 and again["runbook"]["steps"] == v1["runbook"]["steps"],
          status=status)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--profile", default="pi-admin")
    args = parser.parse_args()
    import boto3
    cognito = boto3.Session(profile_name=args.profile, region_name="us-east-1").client("cognito-idp")
    username = "runbook-check-" + secrets.token_hex(6)
    password = secrets.token_urlsafe(28) + "aA1!"
    log, deleted, final = [], False, {}
    try:
        cognito.admin_create_user(UserPoolId=USER_POOL, Username=username, MessageAction="SUPPRESS")
        cognito.admin_set_user_password(UserPoolId=USER_POOL, Username=username, Password=password, Permanent=True)
        token = cognito.initiate_auth(ClientId=CLIENT_ID, AuthFlow="USER_PASSWORD_AUTH",
                                      AuthParameters={"USERNAME": username, "PASSWORD": password})["AuthenticationResult"]["AccessToken"]
        final = run(args.base_url.rstrip("/"), token, log)
    except AssertionError as err:
        log.append({"call": "stopped", "reason": str(err)[:300]})
    finally:
        try:
            cognito.admin_delete_user(UserPoolId=USER_POOL, Username=username)
            deleted = True
        except cognito.exceptions.UserNotFoundException:
            deleted = True
    folder = REPO / "content/runbook-api-check" / datetime.datetime.now().strftime("%Y%m%dT%H%M%S")
    folder.mkdir(parents=True, exist_ok=True)
    result = {"calls": log, "temporary_user_deleted": deleted, "final_status": final.get("status")}
    (folder / "result.json").write_text(json.dumps(result, indent=1))
    if final.get("status") == "done":
        (folder / "runbook.html").write_text(final["html"], encoding="utf-8")
    for entry in log:
        print("[CHECK]", json.dumps(entry))
    print(f"[CHECK] temporary user deleted: {deleted}; saved {folder}")
    return 0 if final.get("status") == "done" else 1


if __name__ == "__main__":
    sys.exit(main())
