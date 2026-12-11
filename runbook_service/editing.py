"""Validate and apply staff edits to a saved runbook."""
import copy
import re

from runbook_service import assemble, checks
from runbook_service.errors import RunbookError

NOT_STATED = "Not stated in the manual"
REVIEW_STATUSES = ("draft", "reviewed", "final")
LIMITS = {"title": 100, "actor": 120, "timing": 160, "action": 1500, "note": 500, "purpose": 1200,
          "prerequisite": 600, "gap_text": 1500, "gap_why": 600, "steps": 40, "prerequisites": 20, "gaps": 20}
TOP_LEVEL = ("purpose", "prerequisites", "steps", "forms", "unsettled")
STEP_TEXT = ("title", "actor", "timing", "action")
LAW_STEP_TEXT = ("actor", "timing")
LAW_FIELDS = ("citation", "pinpoint", "text", "quote", "source", "title")
LAW_LINE_START = "The manual contains no procedure for the legal requirement"

# Editable fields, sent with every version.
EDITABLE = {
    "purpose": True, "prerequisites": True, "unsettled": True,
    "steps": {"manual": list(STEP_TEXT), "staff": list(STEP_TEXT), "law": list(LAW_STEP_TEXT),
              "requirement": ["note"], "add": True, "remove": "manual and staff steps", "reorder": True},
    "forms": ["completed_by", "note"],
    "limits": {k: v for k, v in LIMITS.items()},
}


FIELD_NAMES = {"title": "Title", "actor": "Performed by", "timing": "Timing", "action": "Action", "note": "Staff note",
               "quote": "Source text", "citation": "Citation", "pinpoint": "Pinpoint", "text": "Text", "source": "Source",
               "why": "Why it matters", "completed_by": "Completed by", "name": "Name", "id": "Step id",
               "required_by": "Legal requirements", "label": "Label", "law_only": "Law-only marker", "origin": "Origin"}
PLAIN = {"purpose": "Purpose", "note": "The change note", "runbook": "The runbook", "unsettled": "Matters not settled",
         "prerequisites": "Prerequisites", "steps": "Steps", "forms": "Forms"}
PATH = re.compile(r"\b(steps|forms|unsettled|prerequisites)\[(\d+)\]((?:\.[a-z_]+|\[\d+\])*)")
PART = {"steps": "Step", "forms": "Form", "unsettled": "Matter not settled", "prerequisites": "Prerequisite"}


def label(path):
    """A field path in words for messages: steps[0].required_by[1].note -> 'Step 1, requirement 2, "Staff note"'."""
    m = PATH.fullmatch(path)
    if not m:
        return PLAIN.get(path, path)
    words = [f"{PART[m.group(1)]} {int(m.group(2)) + 1}"]
    for name, index in re.findall(r"\.([a-z_]+)(?:\[(\d+)\])?", m.group(3)):
        if name == "required_by" and index:
            words.append(f"requirement {int(index) + 1}")
        else:
            words.append(f'"{FIELD_NAMES.get(name, name)}"')
    return ", ".join(words)


def _err(code, message, field):
    """Refuse with the field path for the client and the field in words for the user."""
    message = PATH.sub(lambda m: label(m.group(0)), message)
    head = message.split(" ", 1)[0]
    if head in PLAIN:
        message = PLAIN[head] + message[len(head):]
    raise RunbookError(400, code, message, field)


def ensure_ids(rb):
    """Give an older runbook the fields editing relies on (step ids, origin, edited, the law-only line kind)."""
    rb = copy.deepcopy(rb)
    for s in rb["steps"]:
        s.setdefault("id", f"s{s['n']}")
        s.setdefault("origin", "law" if s.get("law_only") else "manual")
        s.setdefault("edited", False)
    for u in rb["unsettled"]:
        if "kind" not in u and u["text"].startswith(LAW_LINE_START):
            u["kind"] = "law_only"
    return rb


def _text(value, field, limit, required=False, empty=None):
    """A checked staff text value: stripped, within limit, formal; empty -> `empty` unless required."""
    if value is None:
        value = ""
    if not isinstance(value, str):
        _err("INVALID_FIELD", f"{field} must be text.", field)
    value = value.strip()
    if not value:
        if required:
            _err("INVALID_FIELD", f"{field} cannot be empty.", field)
        return empty if empty is not None else ""
    if len(value) > limit:
        _err("INVALID_FIELD", f"{field} must be at most {limit} characters.", field)
    bad = checks.informal(value)
    if bad:
        _err("INFORMAL_TEXT", f"{field} uses first or second person ({', '.join(bad)}). Rewrite it in formal "
                              "third person, for example \"The Auditor selects ...\".", field)
    return value


def _list(value, field, limit):
    if not isinstance(value, list):
        _err("INVALID_FIELD", f"{field} must be a list.", field)
    if len(value) > limit:
        _err("INVALID_FIELD", f"{field} may hold at most {limit} entries.", field)
    return value


def _law_step(r, sid):
    """A law-only step for a requirement whose manual step was removed."""
    return {"id": sid, "n": 0, "title": r.get("title") or f"Compliance with {assemble.cite(r)}", "actor": NOT_STATED,
            "timing": NOT_STATED, "action": r["text"], "source": r["source"], "quote": r["quote"], "forms": [],
            "law_only": True, "label": assemble.LAW_ONLY, "required_by": [{**r, "step": None}], "origin": "law",
            "edited": False}


def _requirements(item, base, field, events):
    """Apply notes on a step's requirements; anything else that differs is refused."""
    if "required_by" not in item:
        return copy.deepcopy(base["required_by"])
    incoming = _list(item["required_by"], f"{field}.required_by", len(base["required_by"]))
    if len(incoming) != len(base["required_by"]):
        _err("READ_ONLY_FIELD", "Legal requirements cannot be added or removed; add a note instead.", f"{field}.required_by")
    out = []
    for j, (r_in, r_base) in enumerate(zip(incoming, base["required_by"])):
        path = f"{field}.required_by[{j}]"
        if not isinstance(r_in, dict):
            _err("INVALID_FIELD", f"{path} must be an object.", path)
        for k in LAW_FIELDS:
            if k in r_in and r_in[k] != r_base.get(k):
                _err("READ_ONLY_FIELD", f"{path}.{k} comes from the law and cannot be edited; add a note instead.",
                     f"{path}.{k}")
        r = copy.deepcopy(r_base)
        note = _text(r_in.get("note", r_base.get("note", "")), f"{path}.note", LIMITS["note"])
        if note != r_base.get("note", ""):
            events.append(("note", base["id"]))
        if note:
            r["note"] = note
        else:
            r.pop("note", None)
        out.append(r)
    return out


def _steps(base_steps, incoming, events):
    incoming = _list(incoming, "steps", LIMITS["steps"])
    by_id = {s["id"]: s for s in base_steps}
    next_id = max([int(s["id"][1:]) for s in base_steps if s["id"][1:].isdigit()] + [0]) + 1
    out, seen = [], set()
    for i, item in enumerate(incoming):
        field = f"steps[{i}]"
        if not isinstance(item, dict):
            _err("INVALID_FIELD", f"{field} must be an object.", field)
        sid = item.get("id")
        if not sid:
            if item.get("required_by"):
                _err("READ_ONLY_FIELD", "A step added by staff cannot carry legal requirements.", f"{field}.required_by")
            step = {"id": f"s{next_id}", "n": 0,
                    "title": _text(item.get("title"), f"{field}.title", LIMITS["title"], required=True),
                    "actor": _text(item.get("actor"), f"{field}.actor", LIMITS["actor"], empty=NOT_STATED),
                    "timing": _text(item.get("timing"), f"{field}.timing", LIMITS["timing"], empty=NOT_STATED),
                    "action": _text(item.get("action"), f"{field}.action", LIMITS["action"], required=True),
                    "source": None, "quote": None, "forms": [], "law_only": False, "label": "", "required_by": [],
                    "origin": "staff", "edited": False}
            next_id += 1
            events.append(("added", step["id"]))
            out.append(step)
            continue
        if sid not in by_id:
            _err("UNKNOWN_STEP", f"{field} names a step that is not in this version.", f"{field}.id")
        if sid in seen:
            _err("INVALID_FIELD", f"{field} repeats a step.", f"{field}.id")
        seen.add(sid)
        base = by_id[sid]
        step = copy.deepcopy(base)
        allowed = LAW_STEP_TEXT if base["law_only"] else STEP_TEXT
        changed = []
        for k in STEP_TEXT:
            if k not in item:
                continue
            if k not in allowed:
                if item[k] != base[k]:
                    _err("READ_ONLY_FIELD", f"{field}.{k} of a law-only step comes from the law and cannot be edited.",
                         f"{field}.{k}")
                continue
            required = k in ("title", "action")
            value = _text(item[k], f"{field}.{k}", LIMITS[k], required=required, empty=None if required else NOT_STATED)
            if value != base[k]:
                step[k] = value
                changed.append(k)
        for k in ("source", "quote", "label", "law_only", "origin"):
            if k in item and item[k] != base.get(k):
                _err("READ_ONLY_FIELD", f"{field}.{k} cannot be edited.", f"{field}.{k}")
        step["required_by"] = _requirements(item, base, field, events)
        if changed:
            step["edited"] = True
            events.append(("edited", sid, changed))
        out.append(step)
    for base in base_steps:
        if base["id"] in seen:
            continue
        if base["law_only"]:
            _err("LAW_STEP_REQUIRED", f'Step {base["n"]} ("{base["title"]}") states a legal requirement and cannot be '
                                      "removed. Add a note to it instead.", "steps")
        events.append(("removed", base["id"], base["n"], base["title"]))
        for r in base["required_by"]:
            moved = _law_step(r, f"s{next_id}")
            next_id += 1
            out.append(moved)
            events.append(("moved", moved["id"], base["n"]))
    kept = [s["id"] for s in out if s["id"] in by_id]
    if kept != [s["id"] for s in base_steps if s["id"] in set(kept)]:
        events.append(("reordered",))
    for n, s in enumerate(out, 1):
        s["n"] = n
    return out


def _forms(base_forms, steps, incoming, events):
    """Rebuild the forms table from the steps, then apply edits to completed_by and note."""
    rows = []
    for f in base_forms:
        where = [s["n"] for s in steps if any(x["name"].lower() == f["name"].lower() for x in s["forms"])]
        if where:
            rows.append({**copy.deepcopy(f), "steps": where})
    if incoming is None:
        return rows
    by_name = {f["name"].lower(): f for f in rows}
    for i, item in enumerate(_list(incoming, "forms", len(base_forms))):
        field = f"forms[{i}]"
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            _err("INVALID_FIELD", f"{field} needs the form name.", f"{field}.name")
        row = by_name.get(item["name"].strip().lower())
        if row is None:
            if item["name"].strip().lower() in {f["name"].lower() for f in base_forms}:
                continue
            _err("UNKNOWN_FORM", f"{field} names a form that is not in this runbook; forms cannot be added.", f"{field}.name")
        if "completed_by" in item:
            value = _text(item["completed_by"], f"{field}.completed_by", LIMITS["actor"], empty=NOT_STATED)
            if value != row["completed_by"]:
                row["completed_by"] = value
                events.append(("form", row["name"]))
                for s in steps:
                    for x in s["forms"]:
                        if x["name"].lower() == row["name"].lower():
                            x["completed_by"] = value
        if "note" in item:
            note = _text(item["note"], f"{field}.note", LIMITS["note"])
            if note != row.get("note", ""):
                events.append(("form", row["name"]))
                if note:
                    row["note"] = note
                else:
                    row.pop("note", None)
    return rows


def _prerequisites(base, incoming, events):
    out = [_text(p, f"prerequisites[{i}]", LIMITS["prerequisite"], required=True)
           for i, p in enumerate(_list(incoming, "prerequisites", LIMITS["prerequisites"]))]
    if out != base:
        events.append(("prerequisites", len(base), len(out)))
    return out


def _unsettled(base, incoming, events):
    out = []
    for i, u in enumerate(_list(incoming, "unsettled", LIMITS["gaps"] + 1)):
        field = f"unsettled[{i}]"
        if not isinstance(u, dict):
            _err("INVALID_FIELD", f"{field} must be an object with text and why.", field)
        if u.get("kind") == "law_only" or str(u.get("text", "")).startswith(LAW_LINE_START):
            continue
        out.append({"text": _text(u.get("text"), f"{field}.text", LIMITS["gap_text"], required=True),
                    "why": _text(u.get("why"), f"{field}.why", LIMITS["gap_why"])})
    if len(out) > LIMITS["gaps"]:
        _err("INVALID_FIELD", f"unsettled may hold at most {LIMITS['gaps']} entries.", "unsettled")
    if out != [{"text": u["text"], "why": u["why"]} for u in base if u.get("kind") != "law_only"]:
        events.append(("unsettled",))
    return out


def _describe(events, steps, base_steps):
    n_of = {s["id"]: s["n"] for s in steps}
    out, notes = [], set()
    for e in events:
        if e[0] == "edited":
            out.append(f"Step {n_of[e[1]]} edited ({', '.join(e[2])})")
        elif e[0] == "added":
            out.append(f"Step {n_of[e[1]]} added")
        elif e[0] == "removed":
            out.append(f'Former step {e[2]} removed ("{e[3]}")')
        elif e[0] == "moved":
            out.append(f"Step {n_of[e[1]]} added for the legal requirement of former step {e[2]}")
        elif e[0] == "reordered":
            out.append("Steps reordered")
        elif e[0] == "note" and e[1] not in notes:
            notes.add(e[1])
            out.append(f"Requirement note changed on step {n_of.get(e[1], '?')}")
        elif e[0] == "form" and f"form:{e[1]}" not in notes:
            notes.add(f"form:{e[1]}")
            out.append(f'Form "{e[1]}" edited')
        elif e[0] == "prerequisites":
            out.append(f"Prerequisites edited ({e[1]} to {e[2]} entries)")
        elif e[0] == "unsettled":
            out.append("Matters not settled edited")
        elif e[0] == "purpose":
            out.append("Purpose edited")
    return out


def apply(base, edits):
    """Apply staff edits to a runbook version."""
    if not isinstance(edits, dict):
        _err("INVALID_FIELD", "runbook must be an object.", "runbook")
    extra = sorted(set(edits) - set(TOP_LEVEL) - {"title", "notice", "details", "references", "quality", "version",
                                                   "agency_to_supply"})
    if extra:
        _err("READ_ONLY_FIELD", f"{extra[0]} cannot be edited.", extra[0])
    base = ensure_ids(base)
    rb = copy.deepcopy(base)
    events = []
    if "purpose" in edits:
        purpose = _text(edits["purpose"], "purpose", LIMITS["purpose"], required=True)
        if purpose != base["purpose"]:
            rb["purpose"] = purpose
            events.append(("purpose",))
    if "prerequisites" in edits:
        rb["prerequisites"] = _prerequisites(base["prerequisites"], edits["prerequisites"], events)
    if "steps" in edits:
        rb["steps"] = _steps(base["steps"], edits["steps"], events)
    rb["forms"] = _forms(base["forms"], rb["steps"], edits.get("forms"), events)
    gaps = _unsettled(base["unsettled"], edits["unsettled"], events) if "unsettled" in edits else \
        [u for u in base["unsettled"] if u.get("kind") != "law_only"]
    line = assemble.law_only_line(rb["steps"])
    rb["unsettled"] = gaps + ([line] if line else [])
    rb["quality"] = {**base["quality"], "law_only_steps": sum(1 for s in rb["steps"] if s["law_only"])}
    return rb, _describe(events, rb["steps"], base["steps"])
