"""Test the live authenticated API using a temporary user, without sending email."""
import argparse
import json
from pathlib import Path
import secrets
import subprocess
import time
import urllib.error
import urllib.request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aws", required=True)
    parser.add_argument("--terraform", required=True)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    repo = args.repo.resolve()
    result = subprocess.run([args.terraform, "output", "-json", "chat"], cwd=repo / "infra/bedrock-dev", capture_output=True, text=True, check=True)
    config = json.loads(result.stdout)
    def aws(operation, request):
        response = subprocess.run([args.aws, "cognito-idp", operation, "--region", "us-east-1", "--cli-input-json", json.dumps(request), "--no-cli-pager"], capture_output=True, text=True)
        if response.returncode:
            raise RuntimeError(f"Cognito {operation} failed: {response.stderr}")
        return json.loads(response.stdout) if response.stdout.strip() else {}
    username = "backend-smoke-" + secrets.token_hex(6)
    password = secrets.token_urlsafe(28) + "aA1!"
    created = False
    summary = []
    def probe(name, token, payload, expected_http, expected_status=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        request = urllib.request.Request(config["endpoint"], data=json.dumps(payload).encode(), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=35) as response:
                status, body = response.status, json.load(response)
        except urllib.error.HTTPError as error:
            status, body = error.code, json.load(error)
        passed = status == expected_http and (expected_status is None or body.get("status") == expected_status)
        if name == "evidence" or name == "division":
            passed = passed and bool(body.get("citations")) and body.get("draft") is True and body.get("generated") is False
        if name == "division":
            passed = passed and all("/authority/" in s["source_uri"] or "/manual/PE-" in s["source_uri"] for s in body.get("citations", []))
        summary.append({"case": name, "http_status": status, "passed": passed, "response": body})
        print(name, status, "PASS" if passed else "FAIL", flush=True)
        time.sleep(0.7)
    try:
        aws("admin-create-user", {"UserPoolId": config["user_pool_id"], "Username": username, "MessageAction": "SUPPRESS"})
        created = True
        aws("admin-set-user-password", {"UserPoolId": config["user_pool_id"], "Username": username, "Password": password, "Permanent": True})
        auth = aws("initiate-auth", {"ClientId": config["client_id"], "AuthFlow": "USER_PASSWORD_AUTH", "AuthParameters": {"USERNAME": username, "PASSWORD": password}})["AuthenticationResult"]
        access = auth["AccessToken"]
        probe("unauthenticated", None, {"question": "What is the review procedure?"}, 401)
        probe("id-token-rejected", auth["IdToken"], {"question": "Test?"}, 403)
        probe("invalid-request", access, {"question": ""}, 400)
        probe("generation-disabled", access, {"question": "What is the review procedure?"}, 503)
        probe("evidence", access, {"question": "What are the review procedures?", "mode": "evidence"}, 200, "retrieval_only")
        probe("division", access, {"question": "How are routine case reviews performed?", "division": "PE", "mode": "evidence"}, 200, "retrieval_only")
    finally:
        if created:
            aws("admin-delete-user", {"UserPoolId": config["user_pool_id"], "Username": username})
            print("Temporary test user deleted.", flush=True)
        output = repo / "content/chat-validation/api-smoke.json"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps({"temporary_user_deleted": created, "checks": summary}, ensure_ascii=False, indent=2), encoding="utf-8")
    if not all(row["passed"] for row in summary) or len(summary) != 6:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
