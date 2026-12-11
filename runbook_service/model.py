"""Model call helpers: JSON parsing, one repair retry and a call cap."""
import json
import logging
import re

from runbook_service.errors import RunbookError

log = logging.getLogger("runbook_service")


class Capped:
    """Wraps a backend so one request can make at most `cap` model calls."""

    def __init__(self, backend, cap):
        self._backend, self.left = backend, cap
        self.trace = []

    def __getattr__(self, name):
        return getattr(self._backend, name)

    def generate(self, system, user, max_tokens=2000):
        """Call the model if calls are left."""
        if self.left <= 0:
            raise RunbookError(429, "RUNBOOK_CALL_LIMIT", "This request reached its model call limit.")
        self.left -= 1
        raw = self._backend.generate(system, user, max_tokens)
        self.trace.append({"system": system[:200], "user": user, "reply": raw})
        return raw


def parse(raw):
    """Parse a json object from a model reply, allowing a code fence."""
    fenced = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", raw or "", re.DOTALL)
    try:
        value = json.loads(fenced.group(1) if fenced else raw)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def call_json(backend, system, user, max_tokens, check=None):
    """Ask for a json object; repair once on bad json or on problems found by `check`."""
    raw = backend.generate(system, user, max_tokens)
    data = parse(raw)
    problems = ["the reply was not a single JSON object"] if data is None else (check(data) if check else [])
    if not problems:
        return data, []
    log.info("[MODEL] repairing reply: %s", "; ".join(problems)[:300])
    repair = (user + "\n\nYour previous reply:\n" + (raw or "")[:12000] + "\n\nIt had these problems:\n- "
              + "\n- ".join(problems) + "\nReturn the complete corrected JSON object only.")
    second = parse(backend.generate(system, repair, max_tokens))
    if second is None:
        if data is None:
            raise RunbookError(502, "INVALID_MODEL_RESPONSE", "The model did not return a usable reply.")
        return data, problems
    return second, (check(second) if check else [])
