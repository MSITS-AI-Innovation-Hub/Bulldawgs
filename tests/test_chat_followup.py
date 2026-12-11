"""Tests for follow-up question handling (synthetic evidence)."""

import pytest

from chat_service.service import ChatError, chat
from tests.test_chat import FakeBackend


FOLLOW = "The question asks about closed cases; ask whether a closed-only review is meant."


def _checking(blocked=None):
    """A backend that records every output check and blocks (or flags) the follow-up text when told to."""
    backend = FakeBackend()
    backend.output = {**backend.output, "follow_up": FOLLOW}
    backend.outputs = []

    def check_output(question, context, answer):
        backend.outputs.append(answer)
        if answer == FOLLOW and blocked == "raise":
            raise ChatError(422, "OUTPUT_SAFETY_BLOCKED", "blocked")
        if answer == FOLLOW and blocked == "warn":
            return {"code": "LOW_RELEVANCE", "message": "low"}
        return None
    backend.check_output = check_output
    return backend


def test_follow_up_passes_the_output_guardrail_before_it_is_added():
    backend = _checking()
    result = chat({"question": "How many items?"}, backend)
    assert backend.outputs == ["The test checklist has three items. [S1]", FOLLOW]
    assert result["answer"].endswith("\n\nTo narrow this: " + FOLLOW)


@pytest.mark.parametrize("blocked", ["raise", "warn"])
def test_blocked_follow_up_is_dropped_and_the_answer_kept(blocked):
    result = chat({"question": "How many items?"}, _checking(blocked))
    assert result["answer"] == "The test checklist has three items. [S1]"
    assert "warnings" not in result


@pytest.mark.parametrize("follow", ["", "   ", "See [S1] for more.", "The passage (S1 P17) ends early.", "x" * 401, "Visit https://example.org."])
def test_empty_or_unsafe_follow_up_is_not_added(follow):
    backend = FakeBackend()
    backend.output = {**backend.output, "follow_up": follow}
    assert chat({"question": "How many items?"}, backend)["answer"] == "The test checklist has three items. [S1]"


def test_follow_up_must_be_a_string():
    backend = FakeBackend()
    backend.output = {**backend.output, "follow_up": ["not", "a", "string"]}
    with pytest.raises(ChatError):
        chat({"question": "How many items?"}, backend)


def test_schema_asks_for_follow_up():
    from chat_service.service import MODEL_OUTPUT_SCHEMA
    assert "follow_up" in MODEL_OUTPUT_SCHEMA["required"]
    assert MODEL_OUTPUT_SCHEMA["properties"]["follow_up"] == {"type": "string"}
