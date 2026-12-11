"""Metered AWS backend: Bedrock model, knowledge base, guardrail and S3."""
import json
import logging
import os
import threading

from runbook_service.errors import RunbookError

log = logging.getLogger("runbook_service")

MODEL = "us.anthropic.claude-sonnet-4-6"
KB = os.environ.get("KNOWLEDGE_BASE_ID", "")  # local runs: set to the bedrock-dev knowledge_base_id output
GUARDRAIL_NAME = "pi-assistant-dev-chat"


class AWSBackend:
    """Backend over boto3."""

    def __init__(self, meter, profile=None, region="us-east-1", model=MODEL, guardrail=None, bucket=None, kb=KB):
        import boto3
        from botocore.config import Config
        session = boto3.Session(profile_name=profile, region_name=region)
        if guardrail is None:
            # Local use: look up the guardrail and bucket.
            account = session.client("sts").get_caller_identity()["Account"]
            bedrock = session.client("bedrock")
            guard = next(g for g in bedrock.list_guardrails()["guardrails"] if g["name"] == GUARDRAIL_NAME)
            versions = [g["version"] for g in bedrock.list_guardrails(guardrailIdentifier=guard["id"])["guardrails"]
                        if g["version"].isdigit()]
            guardrail, bucket = (guard["id"], max(versions, key=int)), f"pi-assistant-content-{account}"
        self.guardrail, self.version = guardrail
        self.bucket, self.model, self.meter, self.kb = bucket, model, meter, kb
        config = Config(connect_timeout=5, read_timeout=180, retries={"mode": "adaptive", "total_max_attempts": 2})
        self.runtime = session.client("bedrock-runtime", config=config)
        self.agent = session.client("bedrock-agent-runtime", config=config)
        self.s3 = session.client("s3", config=config)
        self._cache, self._lock = {}, threading.Lock()

    @classmethod
    def from_env(cls, meter, env):
        """Build the backend inside Lambda from its environment variables (no lookups, no profile)."""
        return cls(meter, profile=None, model=env["MODEL_ID"], guardrail=(env["GUARDRAIL_ID"], env["GUARDRAIL_VERSION"]),
                   bucket=env["CONTENT_BUCKET"], kb=env["KNOWLEDGE_BASE_ID"])

    def _guard(self, source, content):
        self.meter.reserve_guardrail()
        return self.runtime.apply_guardrail(guardrailIdentifier=self.guardrail, guardrailVersion=self.version,
                                            source=source, content=content)

    def check_input(self, text):
        """Guardrail input check. raises RunbookError 422 when blocked."""
        if self._guard("INPUT", [{"text": {"text": text[:20000], "qualifiers": ["guard_content"]}}]).get("action") != "NONE":
            raise RunbookError(422, "GUARDRAIL_BLOCKED", "The text did not pass the safety check. Leave out personal case information.")

    def check_grounding(self, source, query, text):
        """Contextual grounding of one item against its source window."""
        r = self._guard("OUTPUT", [{"text": {"text": source, "qualifiers": ["grounding_source"]}},
                                   {"text": {"text": query, "qualifiers": ["query"]}},
                                   {"text": {"text": text, "qualifiers": ["guard_content"]}}])
        low = [f"{f['type'].lower()} {round(f['score'], 2)} < {f['threshold']}"
               for a in r.get("assessments", []) for f in a.get("contextualGroundingPolicy", {}).get("filters", [])
               if f.get("action") != "NONE" and f["type"] != "RELEVANCE"]
        blocked = any(k != "contextualGroundingPolicy" and '"BLOCKED"' in json.dumps(v)
                      for a in r.get("assessments", []) for k, v in a.items())
        if blocked:
            return {"passed": False, "summary": "blocked by a content filter"}
        return {"passed": not low, "summary": ", ".join(low) or "passed"}

    def read_source(self, key):
        """One retrieval package file, cached."""
        with self._lock:
            if key in self._cache:
                return self._cache[key]
        body = self.s3.get_object(Bucket=self.bucket, Key=f"retrieval/dev/{key}")["Body"]
        with body:
            text = body.read(700000).decode("utf-8")
        with self._lock:
            self._cache[key] = text
        return text

    def retrieve(self, query, division, document_type):
        """Knowledge base search over law files (division scope is applied by the caller)."""
        config = {"numberOfResults": 15, "filter": {"equals": {"key": "document_type", "value": document_type}}}
        return self.agent.retrieve(knowledgeBaseId=self.kb, retrievalQuery={"text": query[:1000]},
                                   retrievalConfiguration={"managedSearchConfiguration": config}).get("retrievalResults", [])

    def generate(self, system, user, max_tokens=2000):
        """One Converse call, metered."""
        self.meter.reserve_model()
        r = self.runtime.converse(modelId=self.model, system=[{"text": system}],
                                  messages=[{"role": "user", "content": [{"text": user}]}],
                                  inferenceConfig={"maxTokens": max_tokens, "temperature": 0})
        usage = r.get("usage", {})
        self.meter.record_model(usage.get("inputTokens", 0), usage.get("outputTokens", 0))
        if r.get("stopReason") != "end_turn":
            raise RunbookError(502, "INCOMPLETE_MODEL_RESPONSE", f"The model stopped early ({r.get('stopReason')}).")
        return "".join(b.get("text", "") for b in r["output"]["message"]["content"])
