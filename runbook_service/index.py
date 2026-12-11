"""File index for the runbook planner (titles, headings and offsets; no body text)."""
import json
import logging
import re

log = logging.getLogger("runbook_service")

KEY = "runbook/index.json"
SECTION_MIN_CHARS = 20000  # Longer law files are indexed by section.
SECTION = re.compile(r"(?m)^(§\s*\d+\.\d+[a-z]?\s+[^\n]{0,120})$")
HEADING = re.compile(r"(?m)^#{2,3}\s+(.+?)\s*$")
SKIP_HEADINGS = {"Agency draft content", "Unresolved review notes"}
THIN = "Not provided: input required from the agency."


def division_of(key):
    """Division code from a manual file name such as "manual/PE-process-1.md" ("" for law files)."""
    name = key.rsplit("/", 1)[-1]
    return name.split("-", 1)[0] if key.startswith("manual/") and "-" in name else ""


def _title(text, key):
    first = (text or "").split("\n", 1)[0]
    return first.lstrip("# ").strip()[:200] if first.startswith("#") else key


def procedure_missing(text):
    """Whether a manual process file says its procedure steps are not provided."""
    m = re.search(r"(?ms)^##\s*Procedure Steps\s*\n(.*?)(?=^##\s|\Z)", text or "")
    return bool(m) and m.group(1).strip().startswith(THIN.rstrip("."))


def entry(key, text, meta=None):
    """One index entry."""
    meta = meta or {}
    kind = "manual" if key.startswith("manual/") else "authority"
    out = {"key": key, "kind": kind, "division": division_of(key), "title": _title(text, key), "chars": len(text)}
    if kind == "manual":
        out["headings"] = [h for h in HEADING.findall(text) if h not in SKIP_HEADINGS][:20]
        out["procedure_missing"] = procedure_missing(text)
        return out
    out["citation"] = str(meta.get("citation") or out["title"])[:200]
    out["edition"] = str(meta.get("edition_as_displayed") or meta.get("requested_snapshot_date") or "")
    if len(text) > SECTION_MIN_CHARS:
        marks = list(SECTION.finditer(text))
        out["sections"] = [{"anchor": m.group(1).strip(), "start": m.start(),
                            "end": marks[i + 1].start() if i + 1 < len(marks) else len(text)}
                           for i, m in enumerate(marks)]
    return out


def build(files):
    """The whole index."""
    return {"version": 1, "files": [entry(k, t, m) for k, (t, m) in sorted(files.items())]}


def load(backend):
    """The index from the backend, or an empty index when it is missing or unreadable."""
    try:
        data = json.loads(backend.read_source(KEY) or "{}")
    except Exception:  # noqa: BLE001
        log.info("[INDEX] no runbook index; planner reading list disabled")
        return {"files": []}
    return data if isinstance(data, dict) and isinstance(data.get("files"), list) else {"files": []}


def by_key(idx):
    return {f["key"]: f for f in idx.get("files", []) if isinstance(f, dict) and "key" in f}


def section(idx, key, anchor):
    """Offsets of one law section, or None."""
    f = by_key(idx).get(key)
    for s in (f or {}).get("sections", []):
        if s.get("anchor") == anchor:
            return s["start"], s["end"]
    return None


def for_planner(idx, division, law_prefixes):
    """Index lines visible to the planner for one division."""
    out = []
    for f in idx.get("files", []):
        if f.get("kind") == "manual" and f.get("division") in (division, "DIR"):
            out.append({"key": f["key"], "title": f["title"], "headings": f.get("headings", [])})
        elif f.get("kind") == "authority" and str(f.get("citation", "")).startswith(tuple(law_prefixes)):
            row = {"key": f["key"], "citation": f["citation"], "title": f["title"]}
            if f.get("sections"):
                row["sections"] = [s["anchor"] for s in f["sections"]]
            out.append(row)
    return out
