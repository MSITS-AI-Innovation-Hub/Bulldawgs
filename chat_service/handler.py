"""API Gateway HTTP API v2 handler. Never logs request or response content."""
import base64
import json
import logging
import os
from functools import lru_cache

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from .service import ChatError, chat, extract_authority_section, source_key, MODEL_OUTPUT_SCHEMA
from .history import History, dispatch
from .dictation import dictation_session


class AWSBackend:
    def __init__(self):
        self.bucket = os.environ["CONTENT_BUCKET"]
        self.generation_enabled = os.environ.get("GENERATION_ENABLED", "false") == "true"
        self.guardrail = os.environ["GUARDRAIL_ID"]
        self.version = os.environ["GUARDRAIL_VERSION"]
        self.kb = os.environ["KNOWLEDGE_BASE_ID"]
        self.model = os.environ["MODEL_ID"]
        config = Config(region_name=os.environ.get("AWS_REGION", "us-east-1"),
                        connect_timeout=2, read_timeout=20,
                        retries={"mode": "adaptive", "total_max_attempts": 1})
        session = boto3.Session()
        self.runtime = session.client("bedrock-runtime", config=config)
        self.retrieval = session.client("bedrock-agent-runtime", config=config)
        self.s3 = session.client("s3", config=config)

    def apply(self, source, content):
        result = self.runtime.apply_guardrail(guardrailIdentifier=self.guardrail,
                                             guardrailVersion=self.version, source=source, content=content)
        if result.get("action") != "NONE":
            signals = []
            for assessment in result.get("assessments", []):
                for policy, field in (("contextualGroundingPolicy", "filters"), ("contentPolicy", "filters"),
                                      ("sensitiveInformationPolicy", "piiEntities")):
                    for item in assessment.get(policy, {}).get(field, []):
                        # Scores and categories only; never content.
                        signals.append({"policy": policy, **{k: item[k] for k in
                                        ("type", "action", "score", "threshold") if k in item}})
                for policy in ("wordPolicy", "topicPolicy"):
                    if assessment.get(policy):
                        signals.append({"policy": policy})
            logging.getLogger(__name__).warning(json.dumps({"event": "guardrail_intervention",
                                                           "source": source, "signals": signals}))
            def has_block(node):
                if isinstance(node, dict):
                    return node.get("action") in ("BLOCKED", "ANONYMIZED") or any(has_block(v) for v in node.values())
                return isinstance(node, list) and any(has_block(v) for v in node)

            assessments = result.get("assessments", [])
            safety_block = any(has_block(a.get(policy, {})) for a in assessments for policy in
                               ("contentPolicy", "sensitiveInformationPolicy", "wordPolicy", "topicPolicy"))
            grounding_block = any(has_block(a.get("contextualGroundingPolicy", {})) for a in assessments)
            filters = [item for assessment in assessments for item in
                       assessment.get("contextualGroundingPolicy", {}).get("filters", [])]
            blocked_filters = [item for item in filters if has_block(item)]
            grounding = [item for item in filters if item.get("type") == "GROUNDING"]
            grounding_passed = bool(grounding) and all(
                item.get("action") == "NONE" and not item.get("detected", False)
                and isinstance(item.get("score"), (int, float))
                and isinstance(item.get("threshold"), (int, float))
                and item["score"] >= item["threshold"] for item in grounding)
            other_block = any(has_block({key: value for key, value in assessment.items()
                                       if key != "contextualGroundingPolicy"}) for assessment in assessments)
            if (source == "OUTPUT" and grounding_passed and not other_block
                    and blocked_filters and all(item.get("type") == "RELEVANCE" for item in blocked_filters)):
                return {"code": "LOW_RELEVANCE", "message":
                        "This answer may not fully address your question. Check the cited passages or ask a more specific follow-up."}
            if source == "INPUT":
                code = "INPUT_SAFETY_BLOCKED"
                message = "This request did not pass the safety checks. Ask a procedural question without personal case information."
            elif safety_block:
                code = "OUTPUT_SAFETY_BLOCKED"
                message = "The generated answer did not pass the safety checks. Please try a different question."
            elif grounding_block:
                code = "OUTPUT_GROUNDING_BLOCKED"
                message = "A source-supported answer could not be verified. Try a more specific question or review the sources."
            else:
                code = "OUTPUT_VERIFICATION_BLOCKED"
                message = "The answer could not be verified. Please try again."
            raise ChatError(422, code, message)

    def check_input(self, text):
        self.apply("INPUT", [{"text": {"text": text, "qualifiers": ["guard_content"]}}])

    def check_output(self, question, context, answer):
        return self.apply("OUTPUT", [{"text": {"text": context, "qualifiers": ["grounding_source"]}},
                              {"text": {"text": question, "qualifiers": ["query"]}},
                              {"text": {"text": answer, "qualifiers": ["guard_content"]}}])

    def retrieve(self, question, division):
        config = {"numberOfResults": 8}
        if division != "all":
            config["filter"] = {"orAll": [{"equals": {"key": "division", "value": division}},
                                             {"equals": {"key": "document_type", "value": "authority"}}]}
        return self.retrieval.retrieve(knowledgeBaseId=self.kb, retrievalQuery={"text": question},
                                      retrievalConfiguration={"managedSearchConfiguration": config}).get("retrievalResults", [])

    def rewrite(self, system, text, schema):
        """One short model call that returns JSON text (used to make a follow-up message standalone)."""
        response = self.runtime.converse(modelId=self.model, system=[{"text": system}],
            messages=[{"role": "user", "content": [{"text": text}]}],
            inferenceConfig={"maxTokens": 300, "temperature": 0},
            outputConfig={"textFormat": {"type": "json_schema", "structure": {"jsonSchema": {
                "name": "chat_service_standalone", "schema": json.dumps(schema)}}}})
        if response.get("stopReason") != "end_turn":
            raise ChatError(502, "INCOMPLETE_MODEL_RESPONSE", "The model did not complete the request.")
        return "".join(b.get("text", "") for b in response.get("output", {}).get("message", {}).get("content", []))

    def authority_section(self, key, section):
        source_key(f"s3://{self.bucket}/{key}", self.bucket)
        if not key.startswith("retrieval/dev/authority/"):
            raise ChatError(502, "INVALID_SOURCE", "Unsupported authority location.")
        response = self.s3.get_object(Bucket=self.bucket, Key=key)
        with response["Body"] as body:
            raw = body.read(2000001)
        if len(raw) > 2000000:
            raise ChatError(502, "SOURCE_REVIEW_REQUIRED", "Authority exceeds the supported section lookup limit.")
        return extract_authority_section(raw.decode("utf-8"), section)

    def review_notes(self, key):
        response = self.s3.get_object(Bucket=self.bucket, Key=key)
        with response["Body"] as body:
            raw = body.read(200001)
        if len(raw) > 200000:
            raise ChatError(502, "SOURCE_REVIEW_REQUIRED", "Source file exceeds the supported review limit.")
        text = raw.decode("utf-8")
        marker = "## Unresolved review notes"
        if marker not in text:
            raise ChatError(502, "SOURCE_REVIEW_REQUIRED", "Flagged source is missing its review notes.")
        return text.split(marker, 1)[1].split("## Agency draft content", 1)[0].strip()

    def generate(self, system, question, context):
        response = self.runtime.converse(modelId=self.model, system=[{"text": system}],
            messages=[{"role": "user", "content": [{"text": json.dumps({"question": question, "evidence": context})}]}],
            inferenceConfig={"maxTokens": 1280, "temperature": 0},
            outputConfig={"textFormat": {"type": "json_schema", "structure": {"jsonSchema": {
                "name": "chat_service_response", "schema": json.dumps(MODEL_OUTPUT_SCHEMA)
            }}}})
        if response.get("stopReason") != "end_turn":
            raise ChatError(502, "INCOMPLETE_MODEL_RESPONSE", "The model did not complete a verifiable answer.")
        return "".join(b.get("text", "") for b in response.get("output", {}).get("message", {}).get("content", []))


@lru_cache(maxsize=1)
def backend():
    return AWSBackend()


def reply(status, payload):
    return {"statusCode": status, "headers": {"content-type": "application/json", "cache-control": "no-store"},
            "body": json.dumps(payload, ensure_ascii=False)}


@lru_cache(maxsize=1)
def history_storage():
    return boto3.resource("dynamodb").Table(os.environ["CHAT_HISTORY_TABLE"]), boto3.client("dynamodb")


def handler(event, context):
    try:
        claims = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})
        if claims.get("token_use") != "access" or claims.get("client_id") != os.environ["COGNITO_CLIENT_ID"]:
            raise ChatError(401, "UNAUTHORIZED", "A valid sign-in access token is required.")
        body = event.get("body", "")
        if not isinstance(body, str) or len(body) > 12000:
            raise ChatError(400, "INVALID_REQUEST", "Request body is too large.")
        if event.get("isBase64Encoded"):
            body = base64.b64decode(body, validate=True).decode("utf-8")
        if len(body.encode("utf-8")) > 8192:
            raise ChatError(400, "INVALID_REQUEST", "Request body is too large.")
        route = event.get("routeKey", "")
        payload = json.loads(body)
        if route == "POST /chat/dictation/session":
            owner = claims.get("sub")
            if not isinstance(owner, str) or not owner:
                raise ChatError(401, "UNAUTHORIZED", "A valid sign-in access token is required.")
            if payload != {}:
                raise ChatError(400, "INVALID_REQUEST", "Provide an empty JSON object.")
            return reply(200, dictation_session())
        if route.startswith("POST /chat/history/"):
            owner = claims.get("sub")
            if not isinstance(owner, str) or not owner:
                raise ChatError(401, "UNAUTHORIZED", "A valid sign-in access token is required.")
            table, client = history_storage()
            return reply(200, dispatch(route.rsplit("/", 1)[-1], payload, History(table, client, owner),
                                       lambda request, earlier=None: chat(request, backend(), earlier)))
        return reply(200, chat(payload, backend()))
    except ChatError as error:
        return reply(error.status, {"error": {"code": error.code, "message": error.message}, "draft": True})
    except (ValueError, UnicodeError):
        return reply(400, {"error": {"code": "INVALID_JSON", "message": "Provide a valid JSON request."}})
    except (ClientError, BotoCoreError) as error:
        # Log metadata only; never content or tokens.
        details = {"event": "aws_service_error", "exception": type(error).__name__}
        if isinstance(error, ClientError):
            details.update(operation=error.operation_name,
                           code=error.response.get("Error", {}).get("Code"),
                           aws_request_id=error.response.get("ResponseMetadata", {}).get("RequestId"))
        logging.getLogger(__name__).warning(json.dumps(details))
        return reply(503, {"error": {"code": "AWS_UNAVAILABLE", "message": "A required AWS service is unavailable or access is not enabled. Try later."}, "draft": True})
