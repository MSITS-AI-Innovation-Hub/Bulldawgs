"""Collect the laws and documents listed in a chapter's References section."""

from pathlib import Path

import yaml

from .harmonize import _statement_lists
from .template import DOCUMENTS_PATH


def load_documents(path: Path = DOCUMENTS_PATH) -> list[dict]:
    """Read the document register."""
    return yaml.safe_load(Path(path).read_text())


def _series(citation: str) -> str:
    """Return the series part of a POMS citation ("SSA POMS DI 30001.800" --> "SSA POMS DI 30001")."""
    return citation.split(".")[0] if citation.startswith("SSA POMS ") else ""


def _status_text(entry: dict, by_id: dict) -> str:
    """Describe an authority's status for readers."""
    if entry["status"] == "reference_only":
        return "Original agency reference; full text not supplied"
    if entry["status"] in ("outdated", "superseded"):
        new = by_id.get(entry.get("replaced_by"))
        return "Outdated; replaced by " + new["citation"] if new else "Outdated"
    if entry["status"] == "not_public":
        return "Not publicly available; cited by name only"
    return "Current"


def collect_references(chapter: dict, register: list[dict], documents: list[dict]) -> dict:
    """List the laws, unmatched citations, and named documents for one chapter."""
    by_id = {e["id"]: e for e in register}
    by_citation = {e["citation"]: e["id"] for e in register}
    by_series = {_series(e["citation"]): e["id"] for e in register if _series(e["citation"])}
    doc_id = chapter.get("doc_id")

    wanted: list[str] = list(chapter.get("authority", []))
    for proc in chapter.get("processes", []):
        wanted += proc.get("authority", [])
    unmatched: list[str] = []
    for statements in _statement_lists(chapter):
        for st in statements:
            for cite in st.get("citations", []):
                found = by_citation.get(cite) or by_series.get(_series(cite))
                if found:
                    wanted.append(found)
                elif cite not in unmatched:
                    unmatched.append(cite)
    wanted += [e["id"] for e in register if doc_id in e.get("cited_in", [])]

    laws = [dict(by_id[i], status_text=_status_text(by_id[i], by_id)) for i in dict.fromkeys(wanted) if i in by_id]
    unmatched += [i for i in dict.fromkeys(wanted) if i not in by_id and i not in unmatched]
    docs = [d for d in documents if doc_id in d.get("cited_in", [])]
    return {"laws": laws, "unmatched": unmatched, "documents": docs}
