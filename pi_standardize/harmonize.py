"""Make terminology and citation format consistent across chapters."""

import re
from dataclasses import dataclass

# Authority mentions; titled CFR forms precede the bare form.
_MENTION = re.compile(
    r"(?:ST|State) Code(?: chapter)?\s*\u00a7?\s*\d+-\d+(?:-\d+)?"
    r"|\b\d+\s*CFR\s*(?:\u00a7\s*\d+\.\d+|Part\s*\d+|\d+\.\d+)"
    r"|\bCFR\s*\u00a7\s*\d+\.\d+"
    r"|\bIIA Standard (?:\d{4}|#+)"
    r"|(?<!SSA )\bPOMS (?:DI|GN) \d+\.\d+"
    r"|\beCFR\b"
)
# CFR title inferred from the part number when omitted.
_CFR_TITLE_BY_PART = {"200": "2"}
# Outdated citations are kept and flagged.
_OUTDATED = {"2 CFR \u00a7200.61": "outdated: removed 2021-02-22"}
_IIA_REVIEW_ISSUES = {"1110": "reference_only: original agency citation; full standard not supplied"}


@dataclass
class CitationResult:
    normalized: str
    issue: str | None


def normalize_citation(raw: str) -> CitationResult:
    """Return the standard form of one citation and any problem with it."""
    text = raw.strip()
    if text == "eCFR":
        return CitationResult(text, "not_a_citation")
    if m := re.fullmatch(r"(?:ST|State) Code(?: chapter)?\s*\u00a7?\s*(\d+-\d+(?:-\d+)?)", text):
        return CitationResult(f"State Code Ann. \u00a7{m.group(1)}", None)
    if m := re.fullmatch(r"(\d+)\s*CFR\s*Part\s*(\d+)", text):
        return CitationResult(f"{m.group(1)} CFR Part {m.group(2)}", None)
    if m := re.fullmatch(r"(\d+)\s*CFR\s*\u00a7?\s*(\d+\.\d+)", text):
        cite = f"{m.group(1)} CFR \u00a7{m.group(2)}"
        if cite in _OUTDATED:
            return CitationResult(cite, _OUTDATED[cite])
        return CitationResult(cite, None)
    if m := re.fullmatch(r"CFR\s*\u00a7\s*((\d+)\.\d+)", text):
        title = _CFR_TITLE_BY_PART.get(m.group(2))
        if title:
            return CitationResult(f"{title} CFR \u00a7{m.group(1)}", "missing_title_number")
        return CitationResult(text, "missing_title_number")
    if m := re.fullmatch(r"IIA Standard (\S+)", text):
        if set(m.group(1)) == {"#"}:
            return CitationResult(text, "placeholder")
        if m.group(1) in _IIA_REVIEW_ISSUES:
            return CitationResult(text, _IIA_REVIEW_ISSUES[m.group(1)])
    if m := re.fullmatch(r"POMS ((?:DI|GN) \d+\.\d+)", text):
        return CitationResult(f"SSA POMS {m.group(1)}", None)
    return CitationResult(text, "unrecognized")


def find_citations(text: str) -> list[str]:
    """Return citation mentions in the order they appear."""
    return [m.group(0) for m in _MENTION.finditer(text)]


def apply_glossary(text: str, glossary: dict) -> tuple[str, list[str]]:
    """Replace known variants with standard wording, whole words only."""
    changes = []
    pairs = sorted(glossary.get("replacements", []), key=lambda r: -len(r["variant"]))
    for pair in pairs:
        pattern = re.compile(rf"(?<![A-Za-z]){re.escape(pair['variant'])}(?![A-Za-z])")
        text, count = pattern.subn(pair["canonical"], text)
        if count:
            suffix = f" ({pair['flag']})" if pair.get("flag") else ""
            changes.append(f"{pair['variant']} -> {pair['canonical']}{suffix}")
    return text, changes


def _harmonize_statement(st: dict, glossary: dict) -> None:
    """Apply glossary and citation rules to one statement in place."""
    before = st["text"]
    text, changes = apply_glossary(before, glossary)
    flags = [flag for flag in st.get("flags", [])
             if flag != "citation_issue: IIA Standard 1110 -> superseded: 2025-01-09"]
    citations = []

    def _replace(match: re.Match) -> str:
        """Return the normalized form of one citation match and record any issue."""
        raw = match.group(0)
        result = normalize_citation(raw)
        if result.issue:
            flag = f"citation_issue: {raw} -> {result.issue}"
            if flag not in flags:
                flags.append(flag)
        if result.issue in ("placeholder", "not_a_citation", "unrecognized"):
            return raw
        citations.append(result.normalized)
        return result.normalized

    text = _MENTION.sub(_replace, text)
    for change in changes:
        if change.endswith(" (confirm_with_agency)"):
            flag = f"needs_agency_review: terminology {change.removesuffix(' (confirm_with_agency)')}"
        else:
            flag = f"terminology: {change}"
        if flag not in flags:
            flags.append(flag)
    if text != before:
        if st["status"] == "verbatim":
            st["status"] = "edited"
        if st.get("original_text") is None:
            st["original_text"] = before
    st["text"] = text
    st["citations"] = list(dict.fromkeys(st.get("citations", []) + citations))
    st["flags"] = flags


def _statement_lists(chapter: dict):
    """Yield every statement list in a chapter."""
    for value in chapter.get("sections", {}).values():
        if isinstance(value, list):
            yield value
    yield from chapter.get("shared_steps", {}).values()
    for proc in chapter.get("processes", []):
        for value in proc["fields"].values():
            if isinstance(value, list):
                yield value
    for extra in chapter.get("extras", []):
        yield extra["statements"]


def harmonize_chapter(chapter: dict, glossary: dict) -> dict:
    """Apply glossary and citation rules to every statement. Safe to run twice."""
    for statements in _statement_lists(chapter):
        for st in statements:
            _harmonize_statement(st, glossary)
    return chapter
