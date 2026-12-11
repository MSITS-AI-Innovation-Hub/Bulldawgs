"""Assemble a runbook from the brief and checked pass results."""
import re

from runbook_service import catalog

LAW_ONLY = "Required by law; no procedure in the manual"
FORM_STATUS = "Not yet provided by the agency"
NOT_STATED = "Not stated in the manual"
# Blank instruments supplied by the agency, not reports written by staff.
BLANK_FORM = re.compile(r"\b(instrument|form|forms|survey|template|addendum|checklist|questionnaire|worksheet)\b", re.I)
MISSING = re.compile(r"^#+\s*(.+?)\s*\n+\s*Not provided: input required from the agency", re.M)


def _date(day):
    return f"{day.strftime('%B')} {day.day}, {day.year}"


def cite(r):
    """A requirement's citation with its pinpoint, such as "State Code Ann. 10-20-17 (1)"."""
    return r["citation"] + (" " + r["pinpoint"] if r.get("pinpoint") else "")


def law_only_line(steps):
    """The one "Matters not settled" entry that names the law-only steps, or None when there are none."""
    rows = [(s["n"], cite(s["required_by"][0])) for s in steps if s["law_only"] and s["required_by"]]
    if not rows:
        return None
    nums = [str(n) for n, _ in rows]
    where = f"Step {nums[0]}" if len(nums) == 1 else f"Steps {', '.join(nums[:-1])} and {nums[-1]}"
    cites = "; ".join(c for _, c in rows)
    return {"text": f"The manual contains no procedure for the legal requirements in {where} ({cites}).",
            "why": "The runbook states each requirement only; the method of meeting it is to be settled by the division.",
            "kind": "law_only"}


def build(brief, steps_result, law_result, manual_sources, law_sources, today):
    """Build the runbook dict."""
    where = [v for v in (brief.get("program"), brief.get("location"), brief.get("period")) if v]
    title = f"Runbook: {brief['process_title']}" + (", " + ", ".join(where) if where else "")
    role = brief.get("role") or "Program Integrity staff"
    notice = (f"DRAFT: advisory only. Prepared on {_date(today)} at the request of {role}. "
              "The procedure is drawn from draft manual chapters not approved by the agency. The legal sources are "
              "recorded editions and are not certified as current. This runbook is not legal advice.")

    reqs = law_result["requirements"]
    steps = []
    for s in steps_result["steps"]:
        steps.append({**s, "law_only": False, "label": "",
                      "required_by": [r for r in reqs if r["step"] == s["n"]]})
    unsettled = [{"text": g["text"], "why": g["why"]} for g in steps_result["gaps"]]
    for r in reqs:
        if r["step"] is not None:
            continue
        steps.append({"n": len(steps) + 1, "title": r.get("title") or f"Compliance with {cite(r)}", "actor": NOT_STATED,
                      "timing": NOT_STATED, "action": r["text"], "source": r["source"], "quote": r["quote"],
                      "forms": [], "law_only": True, "label": LAW_ONLY, "required_by": [r]})

    line = law_only_line(steps)
    if line:
        unsettled.append(line)
    process_text = manual_sources[0]["text"] if manual_sources else ""
    missing = MISSING.findall(process_text)
    if missing:
        unsettled = [u for u in unsettled if not any(m.lower() in u["text"].lower() for m in missing)]
    for section in reversed(missing):
        unsettled.insert(0, {"text": f'The manual section "{section}" for this process is not provided (input required from the agency).',
                             "why": "The runbook cannot state that part of the procedure until the agency supplies it."})
    supply = [{"text": f'Agency to supply: the "{section}" section of {brief["process_title"]}.', "kind": "section"}
              for section in missing]

    values = {d["name"]: d["value"] for d in brief["details"]}
    forms, by_name = [], {}
    for s in steps:
        for f in s["forms"]:
            key = f["name"].lower()
            if key not in by_name:
                by_name[key] = {"name": f["name"], "completed_by": f["completed_by"], "steps": [],
                                "known": [], "status": FORM_STATUS}
                forms.append(by_name[key])
            row = by_name[key]
            row["steps"].append(s["n"])
            if row["completed_by"] == NOT_STATED and f["completed_by"] != NOT_STATED:
                row["completed_by"] = f["completed_by"]
            for k in f["known"]:
                item = f"{k}: {values[k]}" if k in values else ""
                if item and item not in row["known"]:
                    row["known"].append(item)

    for f in (f for f in forms if BLANK_FORM.search(f["name"])):
        supply.append({"text": f"Agency to supply: the {f['name']}.", "kind": "form"})
    for rule in catalog.division(brief["division"]).get("law_table", []):
        if rule["applies"] == "ask" and (brief.get("law_answers") or {}).get(rule["prefix"]) == "not sure":
            supply.append({"text": f"Agency to confirm whether this process is subject to {rule['note']}.", "kind": "law"})
            unsettled.append({"text": f"Whether this process is subject to {rule['note']} is not confirmed.",
                              "why": "The runbook leaves those requirements out until the agency confirms that they apply."})

    used = {r["source"] for r in reqs}
    laws = [{"citation": s["citation"], "url": s.get("url"), "edition": s.get("edition", ""),
             "kind": "SSA program guidance" if s["citation"].startswith("SSA POMS") else "Law"}
            for s in law_sources if s["id"] in used]
    sections = []
    for s in manual_sources:
        if s["id"] in {x["source"] for x in steps_result["steps"] + steps_result["prerequisites"]}:
            sections.append(s["label"].split(" > ", 1)[-1] if " > " in s["label"] else s["label"])
    label = catalog.division(brief["division"])["label"]
    basis = (f"Program Integrity Manual (draft), {label} chapter"
             + (": " + "; ".join(sections) if sections else "") + ". Name-only references to agency forms and "
             "program manuals are listed as not provided.")

    for s in steps:
        s["id"] = f"s{s['n']}"
        s["origin"] = "law" if s["law_only"] else "manual"
        s["edited"] = False
    return {"title": title, "notice": notice, "agency_to_supply": supply, "purpose": brief["summary"], "details": brief["details"],
            "prerequisites": [p["text"] for p in steps_result["prerequisites"]], "steps": steps, "forms": forms,
            "unsettled": unsettled, "references": {"laws": laws, "basis": basis},
            "quality": {"dropped": len(steps_result["dropped"]) + len(law_result["dropped"]),
                        "law_only_steps": sum(1 for s in steps if s["law_only"]), "flags": []}}
