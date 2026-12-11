"""Find missing or questionable content for the gap report."""

import re

from .models import Block, Gap
from .template import Template

_INCOMPLETE = re.compile(r"^.{1,40}:\s*$")
_AUTHOR_NOTE = re.compile(r"\(break [^)]*down\)|\bTBD\b|\*\*\*|\(can tweak\)", re.IGNORECASE)


def _iter_lists(chapter: dict, headings: dict):
    """Yield (location, statements) for every statement list in the chapter."""
    for sec_id, value in chapter.get("sections", {}).items():
        if isinstance(value, list):
            yield headings.get(sec_id, sec_id), value
    for name, statements in chapter.get("shared_steps", {}).items():
        yield f"Steps Common to All Reviews ({name})", statements
    for proc in chapter.get("processes", []):
        for field_id, value in proc["fields"].items():
            if isinstance(value, list):
                yield f"Processes > {proc['name']} > {headings.get(field_id, field_id)}", value
    for extra in chapter.get("extras", []):
        yield f"Division-Specific Procedures > {extra['heading']}", extra["statements"]


def _is_incomplete(statements: list[dict], i: int) -> bool:
    """Tell whether a short "Label:" entry has no description after it."""
    if "###" in statements[i]["text"]:
        return True
    if not _INCOMPLETE.match(statements[i]["text"]):
        return False
    nxt = statements[i + 1]["text"] if i + 1 < len(statements) else None
    return nxt is None or bool(_INCOMPLETE.match(nxt))


def find_gaps(chapter: dict, template: Template, blocks: list[Block], contradictions: list[dict] | None = None) -> list[Gap]:
    """List the gaps in a chapter."""
    doc = chapter["doc_id"]
    gaps: list[Gap] = []
    sections = template.part1 if chapter.get("part") == "part1" else template.division
    headings = {s.id: s.heading for s in sections + template.process_block}
    present = chapter.get("sections", {})
    for sec in sections:
        if not sec.required:
            continue
        if sec.id == "processes":
            if not chapter.get("processes"):
                gaps.append(Gap(doc, sec.heading, "missing_required", "No audit or review processes described"))
            continue
        if not present.get(sec.id):
            gaps.append(Gap(doc, sec.heading, "missing_required", "Not provided: input required from the agency"))
    for proc in chapter.get("processes", []):
        for field in template.process_block:
            if field.required and not proc["fields"].get(field.id):
                gaps.append(Gap(doc, f"Processes > {proc['name']} > {field.heading}", "missing_required",
                                "Not provided: input required from the agency"))
    for location, statements in _iter_lists(chapter, headings):
        for i, st in enumerate(statements):
            issue_flags = [f for f in st["flags"] if f.startswith("citation_issue:")]
            placeholder = [f for f in issue_flags if f.endswith("-> placeholder")]
            if placeholder:
                gaps.append(Gap(doc, location, "placeholder", f"{st['source']}: {placeholder[0]}"))
            elif _is_incomplete(statements, i):
                gaps.append(Gap(doc, location, "placeholder", f"{st['source']}: incomplete entry \"{st['text']}\""))
            elif _AUTHOR_NOTE.search(st["text"]):
                gaps.append(Gap(doc, location, "placeholder", f"{st['source']}: author note \"{_AUTHOR_NOTE.search(st['text']).group(0)}\""))
            for flag in issue_flags:
                if flag not in placeholder:
                    gaps.append(Gap(doc, location, "citation_issue", f"{st['source']}: {flag.removeprefix('citation_issue: ')}"))
            for flag in st["flags"]:
                if flag.startswith("needs_agency_review:"):
                    gaps.append(Gap(doc, location, "needs_agency_review", f"{st['source']}: {flag.removeprefix('needs_agency_review: ')}"))
                elif flag.startswith("edit:"):
                    gaps.append(Gap(doc, location, "edited_text", f"{st['source']}: {flag.removeprefix('edit: ')}"))
            if st["status"] == "new":
                gaps.append(Gap(doc, location, "needs_agency_review", f"New text: {st['text']}"))
    for extra in chapter.get("extras", []):
        for flag in extra.get("flags", []):
            gaps.append(Gap(doc, f"Division-Specific Procedures > {extra['heading']}", "needs_agency_review", flag))
    for block_id in chapter.get("unmapped", []):
        gaps.append(Gap(doc, block_id, "unmapped_source", "Source block not placed in the template or excluded"))
    for block in blocks:
        if block.struck:
            gaps.append(Gap(doc, block.id, "struck_text", f"Struck through in draft, excluded: \"{block.text}\""))
        if block.kind == "image" and block.has_alt_text is False:
            gaps.append(Gap(doc, block.id, "needs_alt_text", "Image in draft has no alternative text"))
    for item in contradictions or []:
        if item.get("doc_id") == doc:
            gaps.append(Gap(doc, item["location"], "contradiction", item["detail"]))
    return gaps


def render_gap_report(gaps: list[Gap]) -> str:
    """Render gaps as a Markdown report grouped by document."""
    lines = ["# Gap Report", "", "Items that need input or confirmation from the agency before the manual is final.", ""]
    for doc in sorted({g.doc_id for g in gaps}):
        doc_gaps = [g for g in gaps if g.doc_id == doc]
        lines += [f"## {doc}", "", f"{len(doc_gaps)} items.", "", "| Location | Kind | Detail |", "|---|---|---|"]
        lines += [f"| {g.location} | {g.kind} | {g.detail.replace('|', '/')} |" for g in doc_gaps]
        lines.append("")
    return "\n".join(lines)
