"""Tests for chat retrieval context (synthetic evidence)."""
import json

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError

from chat_service.service import chat
from tests.test_chat import FakeBackend


EARLIER = [{"question": "Who receives the Review Summary?", "answer": "Program staff receive it. [S1]"}]


def _rewriting(reply):
    backend = FakeBackend()
    backend.seen = []
    backend.retrieve = lambda question, division: backend.seen.append(question) or backend.rows
    backend.rewrite = lambda system, text, schema: reply if not callable(reply) else reply(text)
    return backend


def test_follow_up_is_answered_as_a_standalone_question_and_shown():
    backend = _rewriting(json.dumps({"question": "How long do program staff have to respond to the Review Summary?"}))
    result = chat({"question": "And how long do they have to respond?"}, backend, EARLIER)
    assert backend.seen == ["How long do program staff have to respond to the Review Summary?"]
    assert result["interpreted_as"] == "How long do program staff have to respond to the Review Summary?"
    assert backend.inputs[:2] == ["And how long do they have to respond?",
                                  "How long do program staff have to respond to the Review Summary?"]


def test_earlier_turns_are_sent_trimmed_and_as_data():
    sent = []
    backend = _rewriting(lambda text: sent.append(json.loads(text)) or json.dumps({"question": "Q"}))
    long = [{"question": f"q{i}", "answer": "a" * 2000} for i in range(5)]
    chat({"question": "and then?"}, backend, long)
    assert [t["question"] for t in sent[0]["earlier_turns"]] == ["q2", "q3", "q4"]
    assert all(len(t["answer"]) == 800 for t in sent[0]["earlier_turns"])
    assert sent[0]["latest_message"] == "and then?"


@pytest.mark.parametrize("reply", ["not json", json.dumps({"question": ""}), json.dumps({"question": "x" * 1001}),
                                   json.dumps({"other": "y"}), json.dumps({"question": "bad\x00"})])
def test_failed_rewrite_answers_the_message_as_typed(reply):
    backend = _rewriting(reply)
    result = chat({"question": "What about Program C?"}, backend, EARLIER)
    assert backend.seen == ["What about Program C?"] and "interpreted_as" not in result


def test_unchanged_or_first_message_has_no_interpretation():
    backend = _rewriting(json.dumps({"question": "What is a Group 2 deficiency?"}))
    assert "interpreted_as" not in chat({"question": "What is a Group 2 deficiency?"}, backend, EARLIER)
    assert "interpreted_as" not in chat({"question": "What is a Group 2 deficiency?"}, backend)


@pytest.mark.parametrize("error", [
    ClientError({"Error": {"Code": "ThrottlingException", "Message": "slow down"}}, "Converse"),
    EndpointConnectionError(endpoint_url="https://bedrock-runtime.example"),
])
def test_rewrite_aws_error_falls_back_to_the_typed_question(error):
    def fail(text):
        raise error
    backend = _rewriting(fail)
    result = chat({"question": "And how long do they have to respond?"}, backend, EARLIER)
    assert backend.seen == ["And how long do they have to respond?"]
    assert result["status"] == "answered" and "interpreted_as" not in result
