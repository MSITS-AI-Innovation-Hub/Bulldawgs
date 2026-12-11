import base64
import importlib
import json
import pytest

handler_module = importlib.import_module("chat_service.handler")


def event(body, token_use="access", client="test-client"):
    return {"body": body, "requestContext": {"authorizer": {"jwt": {"claims": {
        "token_use": token_use, "client_id": client}}}}}


@pytest.mark.parametrize("token_use,client", [("id", "test-client"), ("access", "other"), ("", "")])
def test_handler_rejects_wrong_token_claims(monkeypatch, token_use, client):
    monkeypatch.setenv("COGNITO_CLIENT_ID", "test-client")
    result = handler_module.handler(event('{}', token_use, client), None)
    assert result["statusCode"] == 401
    assert result["headers"]["cache-control"] == "no-store"


@pytest.mark.parametrize("body", ["invalid-json", "x" * 12001, "\u4e00" * 3000])
def test_handler_rejects_bad_or_large_body(monkeypatch, body):
    monkeypatch.setenv("COGNITO_CLIENT_ID", "test-client")
    result = handler_module.handler(event(body), None)
    assert result["statusCode"] == 400


def test_handler_decodes_base64_body(monkeypatch):
    monkeypatch.setenv("COGNITO_CLIENT_ID", "test-client")
    monkeypatch.setattr(handler_module, "backend", lambda: object())
    monkeypatch.setattr(handler_module, "chat", lambda payload, backend: {"question": payload["question"]})
    request = event(base64.b64encode(b'{"question":"Synthetic?"}').decode())
    request["isBase64Encoded"] = True
    result = handler_module.handler(request, None)
    assert result["statusCode"] == 200
    assert json.loads(result["body"])["question"] == "Synthetic?"


def test_dictation_route_requires_owner_and_empty_payload(monkeypatch):
    monkeypatch.setenv("COGNITO_CLIENT_ID", "test-client")
    signed = {"url": "wss://example.invalid/mock", "sampleRate": 16000}
    monkeypatch.setattr(handler_module, "dictation_session", lambda: signed)
    request = event('{}')
    request["routeKey"] = "POST /chat/dictation/session"
    assert handler_module.handler(request, None)["statusCode"] == 401
    request["requestContext"]["authorizer"]["jwt"]["claims"]["sub"] = "test-user"
    request["body"] = '{"language":"fr-FR"}'
    assert handler_module.handler(request, None)["statusCode"] == 400
    request["body"] = "{}"
    response = handler_module.handler(request, None)
    assert response["statusCode"] == 200
    assert response["headers"]["cache-control"] == "no-store"
    assert json.loads(response["body"]) == signed


def test_aws_failure_returns_no_sensitive_error(monkeypatch):
    monkeypatch.setenv("COGNITO_CLIENT_ID", "test-client")
    def fail():
        raise handler_module.ClientError({"Error": {"Code": "AccessDeniedException", "Message": "sensitive debug value"}}, "Retrieve")
    monkeypatch.setattr(handler_module, "backend", fail)
    result = handler_module.handler(event('{"question":"Synthetic?"}'), None)
    assert result["statusCode"] == 503
    assert "sensitive" not in result["body"]


def test_aws_failure_logs_only_safe_service_metadata(monkeypatch, caplog):
    monkeypatch.setenv("COGNITO_CLIENT_ID", "test-client")
    def fail():
        raise handler_module.ClientError({"Error": {"Code": "AccessDeniedException", "Message": "private request content"},
                                          "ResponseMetadata": {"RequestId": "synthetic-request"}}, "Converse")
    monkeypatch.setattr(handler_module, "backend", fail)
    response = handler_module.handler(event('{"question":"Synthetic?"}'), None)
    assert response["statusCode"] == 503
    assert "AccessDeniedException" in caplog.text
    assert "Converse" in caplog.text
    assert "synthetic-request" in caplog.text
    assert "private request content" not in caplog.text
    assert "Synthetic?" not in caplog.text


def test_guardrail_block_logs_scores_without_source_text(caplog):
    from types import SimpleNamespace
    backend = handler_module.AWSBackend.__new__(handler_module.AWSBackend)
    backend.guardrail, backend.version = "test", "1"
    backend.runtime = SimpleNamespace(apply_guardrail=lambda **kwargs: {
        "action": "GUARDRAIL_INTERVENED", "assessments": [{
            "contextualGroundingPolicy": {"filters": [
                {"type": "RELEVANCE", "score": 0.4, "threshold": 0.7, "action": "BLOCKED", "match": "private evidence"}]} }]})
    with pytest.raises(handler_module.ChatError) as caught:
        backend.apply("OUTPUT", [{"text": {"text": "private answer"}}])
    assert caught.value.status == 422
    assert "source-supported" in caught.value.message
    assert "RELEVANCE" in caplog.text and "0.4" in caplog.text and "0.7" in caplog.text
    assert "private evidence" not in caplog.text and "private answer" not in caplog.text


@pytest.mark.parametrize("source,assessment,expected", [
    ("INPUT", {"sensitiveInformationPolicy": {"piiEntities": [{"type": "US_SOCIAL_SECURITY_NUMBER", "action": "BLOCKED"}]}}, "INPUT_SAFETY_BLOCKED"),
    ("INPUT", {"contentPolicy": {"filters": [{"type": "PROMPT_ATTACK", "action": "BLOCKED"}]}}, "INPUT_SAFETY_BLOCKED"),
    ("OUTPUT", {"contextualGroundingPolicy": {"filters": [{"type": "GROUNDING", "action": "BLOCKED"}]}}, "OUTPUT_GROUNDING_BLOCKED"),
    ("OUTPUT", {"contextualGroundingPolicy": {"filters": [{"type": "RELEVANCE", "action": "BLOCKED"}]}}, "OUTPUT_GROUNDING_BLOCKED"),
    ("OUTPUT", {"sensitiveInformationPolicy": {"piiEntities": [{"action": "BLOCKED"}]}}, "OUTPUT_SAFETY_BLOCKED"),
    ("OUTPUT", {"contextualGroundingPolicy": {"filters": [{"action": "BLOCKED"}]},
                "contentPolicy": {"filters": [{"action": "BLOCKED"}]}}, "OUTPUT_SAFETY_BLOCKED"),
    ("OUTPUT", {}, "OUTPUT_VERIFICATION_BLOCKED"),
])
def test_handler_returns_specific_guardrail_error_code(monkeypatch, source, assessment, expected):
    from types import SimpleNamespace
    backend = handler_module.AWSBackend.__new__(handler_module.AWSBackend)
    backend.guardrail, backend.version = "test", "1"
    backend.runtime = SimpleNamespace(apply_guardrail=lambda **kwargs: {
        "action": "GUARDRAIL_INTERVENED", "assessments": [assessment]})
    monkeypatch.setenv("COGNITO_CLIENT_ID", "test-client")
    monkeypatch.setattr(handler_module, "backend", lambda: backend)
    monkeypatch.setattr(handler_module, "chat", lambda payload, actual: actual.apply(source, []))
    response = handler_module.handler(event('{"question":"Synthetic?"}'), None)
    assert response["statusCode"] == 422
    body = json.loads(response["body"])
    assert body["error"]["code"] == expected
    assert body["error"]["message"]
    assert body["draft"] is True
    assert "assessments" not in body and "signals" not in body


def test_generation_requests_schema_constrained_json_without_disabling_validation():
    from types import SimpleNamespace
    from chat_service.service import MODEL_OUTPUT_SCHEMA
    calls = []
    def converse(**kwargs):
        calls.append(kwargs)
        return {"stopReason": "end_turn", "output": {"message": {"content": [{"text": "{}"}]}}}
    backend = handler_module.AWSBackend.__new__(handler_module.AWSBackend)
    backend.model = "synthetic-model"
    backend.runtime = SimpleNamespace(converse=converse)
    assert backend.generate("system", "question", "context") == "{}"
    format = calls[0]["outputConfig"]["textFormat"]
    assert format["type"] == "json_schema"
    schema = json.loads(format["structure"]["jsonSchema"]["schema"])
    assert schema == MODEL_OUTPUT_SCHEMA
    assert schema["additionalProperties"] is False
    assert schema["properties"]["evidence_quotes"]["properties"]["S1"]["items"]["type"] == "string"
    assert calls[0]["inferenceConfig"]["maxTokens"] == 1280


def test_only_low_relevance_returns_warning_after_confirmed_grounding_pass(caplog):
    from types import SimpleNamespace
    backend = handler_module.AWSBackend.__new__(handler_module.AWSBackend)
    backend.guardrail, backend.version = "test", "1"
    backend.runtime = SimpleNamespace(apply_guardrail=lambda **kwargs: {
        "action": "GUARDRAIL_INTERVENED", "assessments": [{"contextualGroundingPolicy": {"filters": [
            {"type": "GROUNDING", "action": "NONE", "score": 0.93, "threshold": 0.7, "detected": False},
            {"type": "RELEVANCE", "action": "BLOCKED", "score": 0.34, "threshold": 0.7}]} }]})
    warning = backend.check_output("question", "evidence", "answer")
    assert warning["code"] == "LOW_RELEVANCE"
    assert "may not fully address" in warning["message"]
    assert "0.93" in caplog.text and "0.34" in caplog.text


@pytest.mark.parametrize("extra", [
    {"contextualGroundingPolicy": {"filters": [
        {"type": "GROUNDING", "action": "BLOCKED", "score": 0.3, "threshold": 0.7},
        {"type": "RELEVANCE", "action": "BLOCKED", "score": 0.3, "threshold": 0.7}]}},
    {"contentPolicy": {"filters": [{"action": "BLOCKED"}]}},
    {"newUnknownPolicy": {"action": "BLOCKED"}},
])
def test_relevance_warning_never_overrides_other_blocks(extra):
    from types import SimpleNamespace
    assessment = {"contextualGroundingPolicy": {"filters": [
        {"type": "GROUNDING", "action": "NONE", "score": 0.93, "threshold": 0.7},
        {"type": "RELEVANCE", "action": "BLOCKED", "score": 0.34, "threshold": 0.7}]}, **extra}
    backend = handler_module.AWSBackend.__new__(handler_module.AWSBackend)
    backend.guardrail, backend.version = "test", "1"
    backend.runtime = SimpleNamespace(apply_guardrail=lambda **kwargs: {
        "action": "GUARDRAIL_INTERVENED", "assessments": [assessment]})
    with pytest.raises(handler_module.ChatError):
        backend.check_output("question", "evidence", "answer")
