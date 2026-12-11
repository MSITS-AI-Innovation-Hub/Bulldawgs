"""Process catalog for the runbook generator, read from template/runbook_processes.yaml."""
from functools import lru_cache
from pathlib import Path

import yaml

DEFAULT = Path(__file__).resolve().parent.parent / "template" / "runbook_processes.yaml"


@lru_cache(maxsize=4)
def load(path=DEFAULT):
    """Read the catalog."""
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def division(div):
    """One division's settings."""
    return load()["divisions"].get(div)


def processes(div):
    """The processes of one division, in manual order."""
    info = division(div)
    return list(info["processes"]) if info else []


def process(div, pid):
    """One process of a division."""
    return next((p for p in processes(div) if p["id"] == pid), None)


LAW_QUESTION = "Is this work subject to {note}?"
LAW_CHOICES = ["Yes", "No", "Not sure"]


def law_rule(div, citation):
    """The law table entry that covers a citation: the longest matching prefix."""
    info = division(div) or {}
    hits = [r for r in info.get("law_table", []) if str(citation or "").startswith(r["prefix"])]
    return max(hits, key=lambda r: len(r["prefix"])) if hits else None


def law_question(rule):
    """The fixed follow-up question for an "ask" entry of the law table."""
    return LAW_QUESTION.format(note=rule["note"])


def law_applies(div, citation, law_answers):
    """Whether a law may be used for a division's runbook."""
    rule = law_rule(div, citation)
    if rule is None:
        return False
    return rule["applies"] == "governs" or (law_answers or {}).get(rule["prefix"]) == "yes"
