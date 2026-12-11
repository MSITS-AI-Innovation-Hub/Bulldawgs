"""Runbook routes: handle(route, payload, backend) -> (status, body)."""
import datetime
import json
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from runbook_service.errors import RunbookError
from runbook_service import assemble, budget, catalog, checks, clarify, law, render, sources, steps
from runbook_service.model import Capped

log = logging.getLogger("runbook_service")

RUNS = Path(__file__).resolve().parent.parent / "content" / "runbook-runs"
TURN_CALLS = 2
DRAFT_CALLS = 8


def _form():
    divisions = []
    for code, info in catalog.load()["divisions"].items():
        divisions.append({"code": code, "label": info["label"],
                          "processes": [{"id": p["id"], "title": p["title"]} for p in info["processes"]]})
    return {"divisions": divisions, "description": {"min": 20, "max": 4000},
            "fields": [{"id": k, "label": v} for k, v in clarify.TEXT_FIELDS.items()]}


def _text(value, limit, name):
    if not isinstance(value, str) or len(value) > limit:
        raise RunbookError(400, "INVALID_BRIEF", f"{name} must be text of at most {limit} characters.")
    return value.strip()


def validate_brief(brief):
    """Check a brief sent back by the client (it may have been edited)."""
    if not isinstance(brief, dict):
        raise RunbookError(400, "INVALID_BRIEF", "Send the brief from the question step.")
    info = catalog.process(brief.get("division"), brief.get("process"))
    if info is None:
        raise RunbookError(400, "INVALID_BRIEF", "The brief names no process of its division.")
    details = brief.get("details")
    if not isinstance(details, list) or len(details) > 30:
        raise RunbookError(400, "INVALID_BRIEF", "Details must be a list of at most 30 items.")
    clean = []
    for d in details:
        if not isinstance(d, dict):
            raise RunbookError(400, "INVALID_BRIEF", "Each detail needs a name and a value.")
        clean.append({"name": _text(d.get("name"), 60, "A detail name"), "value": _text(d.get("value"), 300, "A detail value"),
                      "origin": d.get("origin") if d.get("origin") in ("typed", "found", "answered") else "typed"})
    summary = _text(brief.get("summary"), 1200, "The summary")
    if not summary or checks.informal(summary):
        raise RunbookError(400, "INVALID_BRIEF", "The summary must be formal, third person text.")
    out = {"division": brief["division"], "process": brief["process"], "process_title": info["title"],
           "summary": summary, "details": clean,
           "description": _text(brief.get("description", ""), 4000, "The description"), "answers": []}
    for key in clarify.TEXT_FIELDS:
        out[key] = _text(brief.get(key, "") or "", 120, clarify.TEXT_FIELDS[key])
    out["read"] = _read_list(brief.get("read"), out["division"])
    out["law_answers"] = _law_answers(brief.get("law_answers"), out["division"])
    return out


def _read_list(value, division):
    """The planner's reading list as sent back: only well-formed entries for this division's files."""
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 16:
        raise RunbookError(400, "INVALID_BRIEF", "The reading list must be a list of at most 16 files.")
    out = []
    for r in value:
        if not isinstance(r, dict):
            raise RunbookError(400, "INVALID_BRIEF", "Each reading list entry needs a key.")
        key = _text(r.get("key"), 200, "A reading list key")
        section = _text(r.get("section", "") or "", 200, "A reading list section")
        manual_ok = key.startswith("manual/") and key.endswith(".md") and \
            sources.index.division_of(key) in (division, "DIR")
        if not (manual_ok or (key.startswith("authority/") and key.endswith(".md"))) or ".." in key:
            raise RunbookError(400, "INVALID_BRIEF", "The reading list names a file outside this division.")
        out.append({"key": key, "section": section, "why": _text(r.get("why", "") or "", 200, "A reading list reason")})
    return out


def _law_answers(value, division):
    """Answers to the law table's "ask" questions: {prefix: "yes" | "no" | "not sure"}."""
    if value is None:
        return {}
    asks = {r["prefix"] for r in catalog.division(division).get("law_table", []) if r["applies"] == "ask"}
    if not isinstance(value, dict) or set(value) - asks or \
            any(v not in ("yes", "no", "not sure") for v in value.values()):
        raise RunbookError(400, "INVALID_BRIEF", "The law answers do not match this division's questions.")
    return dict(value)


def _grounding(backend, items, context=""):
    """Advisory grounding checks, four at a time; returns one flag per failed item."""
    def one(item):
        label, source_text, quote, text = item
        verdict = backend.check_grounding(checks.quote_window(source_text, quote) + "\n\n" + context, label, text)
        return None if verdict["passed"] else f"{label}: {verdict['summary']}"
    with ThreadPoolExecutor(max_workers=4) as pool:
        return [f for f in pool.map(one, items) if f]


def render_files(rb):
    """The HTML fragment and the Word file bytes for one runbook version."""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "runbook.docx"
        render.docx(rb, path)
        return render.html(rb), path.read_bytes()


def build(brief, backend):
    """Draft one runbook from a validated brief; no files are written."""
    backend.check_input("\n".join([brief["summary"], *[d["value"] for d in brief["details"]]]))
    capped = Capped(backend, DRAFT_CALLS)
    manual = sources.manual(brief, capped)
    drafted = steps.draft(brief, manual, capped)
    # Empty manual section: build steps from the laws only.
    thin = sources.procedure_missing(brief, capped)
    if not drafted["steps"] and not thin:
        raise RunbookError(422, "NO_STEPS", "No step of the manual could be verified for this process.")
    laws = sources.law(brief, drafted["steps"], capped)
    mapped = law.map(brief, drafted["steps"], laws, capped, law_built=thin)
    if not drafted["steps"] and not mapped["requirements"]:
        raise RunbookError(422, "NO_STEPS", "Neither the manual nor the division's laws give a step for this process.")
    by_id = {s["id"]: s for s in manual + laws}
    items = [(f"Step {s['n']} ({s['title']})", by_id[s["source"]]["text"], s["quote"], s["action"])
             for s in drafted["steps"]]
    items += [(f"Requirement {r['citation']}", by_id[r["source"]]["text"], r["quote"], r["text"])
              for r in mapped["requirements"]]
    context = "Request details: " + "; ".join(f"{d['name']}: {d['value']}" for d in brief["details"])
    flags = _grounding(backend, items, context)
    rb = assemble.build(brief, drafted, mapped, manual, laws, datetime.date.today())
    rb["quality"]["flags"] = flags
    page, data = render_files(rb)
    record = {"brief": brief, "law_built": thin, "manual": [{k: s[k] for k in ("id", "label", "key")} for s in manual],
              "law": [{k: s[k] for k in ("id", "citation", "key", "url", "edition")} for s in laws],
              "steps": drafted, "law_map": mapped, "flags": flags, "runbook": rb, "trace": capped.trace}
    log.info("[RUNBOOK] drafted: %d steps, %d requirements, %d flags", len(rb["steps"]),
             len(mapped["requirements"]), len(flags))
    return {"runbook": rb, "html": page, "docx": data, "record": record}


def _draft(payload, backend, runs):
    brief = validate_brief(payload.get("brief") if isinstance(payload, dict) else None)
    out = build(brief, backend)
    run_id = datetime.datetime.now().strftime("%Y%m%dT%H%M%S-") + uuid.uuid4().hex[:6]
    folder = Path(runs) / run_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "runbook.docx").write_bytes(out["docx"])
    (folder / "runbook.html").write_text(out["html"], encoding="utf-8")
    (folder / "run.json").write_text(json.dumps(out["record"], indent=1, ensure_ascii=False), encoding="utf-8")
    return {"runbook": out["runbook"], "html": out["html"], "run_id": run_id}


def handle(route, payload, backend, runs=RUNS):
    """Dispatch one request."""
    try:
        if route == "form":
            return 200, _form()
        if route == "turn":
            return 200, clarify.turn(payload, Capped(backend, TURN_CALLS))
        if route == "draft":
            return 200, _draft(payload, backend, runs)
        return 404, {"error": {"code": "NOT_FOUND", "message": "Unknown route."}}
    except RunbookError as err:
        return err.status, {"error": {"code": err.code, "message": err.message}}
    except budget.BudgetExceeded as err:
        log.warning("[BUDGET] refused: %s", err)
        return 429, {"error": {"code": "BUDGET_EXCEEDED", "message": f"The development budget is used up: {err}."}}
