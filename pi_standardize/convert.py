"""Convert a .docx draft into numbered source blocks (JSON Lines)."""

import json
import re
from dataclasses import asdict
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from .models import Block

_TYPED_NUMBER = re.compile(r"^\s*(?:\d+[.)]|[\u2022\-\u2013\u00b7])\s+")


def _heading_level(paragraph: Paragraph) -> int | None:
    """Return the Word heading level of a paragraph, if it has a heading style."""
    name = (paragraph.style.name or "") if paragraph.style is not None else ""
    match = re.match(r"Heading (\d)", name)
    if match:
        return int(match.group(1))
    if name == "Title":
        return 1
    return None


def _is_list_item(paragraph: Paragraph) -> bool:
    """Tell whether a paragraph is a list item (numbering or a List style)."""
    ppr = paragraph._p.pPr
    if ppr is not None and ppr.numPr is not None:
        return True
    name = (paragraph.style.name or "") if paragraph.style is not None else ""
    return name.startswith("List")


def _list_depth(paragraph: Paragraph) -> int:
    """Return the list nesting depth of a paragraph."""
    ppr = paragraph._p.pPr
    if ppr is not None and ppr.numPr is not None and ppr.numPr.ilvl is not None:
        return int(ppr.numPr.ilvl.val) + 1
    return 1


def _images(paragraph: Paragraph) -> list[bool]:
    """Return alt-text presence for each image in the paragraph."""
    found = []
    for doc_pr in paragraph._p.iter(qn("wp:docPr")):
        found.append(bool((doc_pr.get("descr") or "").strip()))
    return found


def _is_struck(run, paragraph: Paragraph) -> bool:
    """Tell whether a run is struck through (single or double, direct or by style)."""
    if run.font.strike or run.font.double_strike:
        return True
    for style in (run.style, paragraph.style):
        if style is not None and (style.font.strike or style.font.double_strike):
            return True
    return False


def _split_by_strike(paragraph: Paragraph) -> list[tuple[str, bool]]:
    """Group consecutive runs into (text, struck) segments, including hyperlink text."""
    segments: list[tuple[str, bool]] = []
    runs = []
    for item in paragraph.iter_inner_content():  # includes runs inside hyperlinks
        runs.extend(item.runs if hasattr(item, "runs") else [item])
    for run in runs:
        if not run.text:
            continue
        struck = _is_struck(run, paragraph)
        if segments and segments[-1][1] == struck:
            segments[-1] = (segments[-1][0] + run.text, struck)
        else:
            segments.append((run.text, struck))
    return [(text.strip(), struck) for text, struck in segments if text.strip()]


def _iter_body(document):
    """Yield body paragraphs and tables in document order."""
    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, document)
        elif child.tag == qn("w:tbl"):
            yield Table(child, document)


def extract_blocks(path: Path, doc_id: str) -> list[Block]:
    """Read a .docx file and return its content as numbered blocks in document order."""
    document = Document(str(path))
    raw: list[tuple] = []  # (kind, level, text, struck, has_alt_text)
    for item in _iter_body(document):
        if isinstance(item, Table):
            rows, struck_parts = [], []
            for row in item.rows:
                cells = []
                for cell in row.cells:
                    kept = []
                    for para in cell.paragraphs:
                        for seg, struck in _split_by_strike(para):
                            (struck_parts if struck else kept).append(seg)
                    cells.append(" ".join(kept))
                rows.append(" | ".join(cells))
            text = "\n".join(rows).strip()
            if text:
                raw.append(("table", 0, text, False, None))
            for seg in struck_parts:
                raw.append(("table", 0, seg, True, None))
            continue
        for has_alt in _images(item):
            raw.append(("image", 0, "", False, has_alt))
        level = _heading_level(item)
        if level is not None:
            kind = "heading"
        elif _is_list_item(item):
            kind, level = "list_item", _list_depth(item)
        else:
            kind, level = "paragraph", 0
        for text, struck in _split_by_strike(item):
            if kind in ("list_item", "paragraph"):
                text = _TYPED_NUMBER.sub("", text)
            raw.append((kind, level, text, struck, None))
    return [
        Block(
            id=f"{doc_id}-{i:04d}",
            doc_id=doc_id,
            kind=kind,
            level=level,
            text=text,
            struck=struck,
            has_alt_text=alt,
        )
        for i, (kind, level, text, struck, alt) in enumerate(raw, start=1)
    ]


def write_blocks(blocks: list[Block], out: Path) -> None:
    """Write blocks as JSON Lines, one block per line."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        for block in blocks:
            fh.write(json.dumps(asdict(block), ensure_ascii=False) + "\n")


def read_blocks(path: Path) -> list[Block]:
    """Read blocks written by write_blocks."""
    with path.open(encoding="utf-8") as fh:
        return [Block(**json.loads(line)) for line in fh if line.strip()]
