"""Combine the Introduction and every division chapter into one Word manual."""

from pathlib import Path

from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from .render_docx import _set_language, add_chapter
from .template import Template

MANUAL_TITLE = "Program Integrity Procedures Manual"
TOC_PLACEHOLDER = "Table of contents. If it is empty, right-click here and choose Update Field."


def _add_toc(doc) -> None:
    """Add a table of contents field covering heading levels 1 to 3."""
    para = doc.add_paragraph()
    parts = [("w:fldChar", "begin"), ("w:instrText", ' TOC \\o "1-3" \\h \\z \\u '), ("w:fldChar", "separate")]
    for tag, value in parts:
        run = OxmlElement("w:r")
        el = OxmlElement(tag)
        if tag == "w:fldChar":
            el.set(qn("w:fldCharType"), value)
        else:
            el.set(qn("xml:space"), "preserve")
            el.text = value
        run.append(el)
        para._p.append(run)
    para.add_run(TOC_PLACEHOLDER)
    end = OxmlElement("w:r")
    fld = OxmlElement("w:fldChar")
    fld.set(qn("w:fldCharType"), "end")
    end.append(fld)
    para._p.append(end)


def _update_fields_on_open(doc) -> None:
    """Ask Word to refresh fields (the table of contents) when the file opens."""
    settings = doc.settings.element
    el = settings.find(qn("w:updateFields"))
    if el is None:
        el = OxmlElement("w:updateFields")
        settings.append(el)
    el.set(qn("w:val"), "true")


def render_manual(chapters: list[dict], template: Template, out: Path) -> None:
    """Write the combined manual: title page, contents, then each chapter on a new page."""
    doc = Document()
    _set_language(doc)
    doc.core_properties.title = MANUAL_TITLE
    doc.add_paragraph(MANUAL_TITLE, style="Title")
    doc.add_paragraph("DRAFT: advisory only")
    _add_toc(doc)
    _update_fields_on_open(doc)
    for chapter in chapters:
        doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        add_chapter(doc, chapter, template)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out))
