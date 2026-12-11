"""Run the chat handler on loopback with development AWS configuration."""
import json
import os
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import jwt
from chat_service.handler import handler

root = Path(__file__).resolve().parents[1]
# Settings from the environment; see .env.example.
config = {"region": os.environ.get("VITE_AWS_REGION", "us-east-1"),
          "user_pool_id": os.environ["VITE_COGNITO_USER_POOL_ID"], "client_id": os.environ["VITE_COGNITO_CLIENT_ID"]}
region = config["region"]
settings = json.loads(subprocess.check_output([
    "aws", "lambda", "get-function-configuration", "--function-name", os.environ.get("CHAT_FUNCTION_NAME", "pi-assistant-dev-chat"),
    "--region", region, "--query", "Environment.Variables", "--no-cli-pager",
], text=True))
for key in ("CONTENT_BUCKET", "GENERATION_ENABLED", "GUARDRAIL_ID", "GUARDRAIL_VERSION", "KNOWLEDGE_BASE_ID", "MODEL_ID"):
    os.environ[key] = settings[key]
os.environ.update(AWS_REGION=region, COGNITO_CLIENT_ID=config["client_id"])
issuer = f'https://cognito-idp.{region}.amazonaws.com/{config["user_pool_id"]}'
keys = jwt.PyJWKClient(f"{issuer}/.well-known/jwks.json", timeout=5)

class LocalChat(BaseHTTPRequestHandler):
    def send_json(self, status, body):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path != "/local-chat":
            return self.send_json(404, "{}")
        scheme, _, token = self.headers.get("Authorization", "").partition(" ")
        try:
            if scheme.lower() != "bearer" or not token or len(token) > 8192:
                raise jwt.InvalidTokenError()
            claims = jwt.decode(token, keys.get_signing_key_from_jwt(token).key,
                                algorithms=["RS256"], issuer=issuer,
                                options={"require": ["exp", "iss"], "verify_aud": False})
        except jwt.PyJWTError:
            return self.send_json(401, '{"error":{"code":"UNAUTHORIZED"}}')
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8192:
                raise ValueError()
            body = self.rfile.read(length).decode("utf-8")
        except ValueError:
            return self.send_json(400, '{"error":{"code":"INVALID_REQUEST"}}')
        response = handler({"routeKey": "POST /chat", "body": body,
                            "requestContext": {"authorizer": {"jwt": {"claims": claims}}}}, None)
        self.send_json(response["statusCode"], response["body"])

if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 8765), LocalChat)
    print("Local chat backend ready on 127.0.0.1:8765", flush=True)
    server.serve_forever()
