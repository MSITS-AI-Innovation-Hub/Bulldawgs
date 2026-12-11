"""Render a chapter as an accessible Word document and check accessibility."""

from pathlib import Path

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from .references import collect_references, load_documents
from .template import Template, load_register

NOT_PROVIDED = "Not provided: input required from the agency"
NOT_APPLICABLE_TEXT = "Not applicable"
SHARED_POINTER = "See Steps Common to All Reviews."
IMAGE_PLACEHOLDER = "[Image in source draft not reproduced. Alternative text required from the agency.]"
LAWS_HEADING = "Laws and Standards"
DOCUMENTS_HEADING = "Documents Named but Not Provided"


def _set_language(doc, lang: str = "en-US") -> None:
    """Set the document language so screen readers pick the right voice."""
    doc.core_properties.language = lang
    rpr = doc.styles["Normal"].element.get_or_add_rPr()
    el = rpr.find(qn("w:lang"))
    if el is None:
        el = OxmlElement("w:lang")
        rpr.append(el)
    el.set(qn("w:val"), lang)


def _add_table(doc, text: str) -> None:
    """Add a table from " | "-separated lines, marking row 1 as a repeating header."""
    rows = [line.split(" | ") for line in text.split("\n")]
    width = max(len(r) for r in rows)
    table = doc.add_table(rows=len(rows), cols=width)
    table.style = "Table Grid"
    for r, row in enumerate(rows):
        for c in range(width):
            table.cell(r, c).text = row[c] if c < len(row) else ""
    tr_pr = table.rows[0]._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    tr_pr.append(header)


def _restart_numbering(doc, paragraph) -> None:
    """Give a numbered list its own numbering instance so it starts at 1."""
    numbering = doc.part.numbering_part.element
    style_num = doc.styles["List Number"].element.pPr.numPr.numId.val
    abstract_id = next(n.abstractNumId.val for n in numbering.num_lst if n.numId == style_num)
    num = numbering.add_num(abstract_id)
    num.add_lvlOverride(ilvl=0).add_startOverride(1)
    num_pr = paragraph._p.get_or_add_pPr().get_or_add_numPr()
    num_pr.get_or_add_ilvl().val = 0
    num_pr.get_or_add_numId().val = num.numId
    return num.numId


def _number(doc, para, list_num_id):
    """Attach a paragraph to a step list, starting a new list when list_num_id is None."""
    if list_num_id is None:
        return _restart_numbering(doc, para)
    num_pr = para._p.get_or_add_pPr().get_or_add_numPr()
    num_pr.get_or_add_ilvl().val = 0
    num_pr.get_or_add_numId().val = list_num_id
    return list_num_id


def _add_statements(doc, statements: list[dict], numbered: bool = False, label_level: int = 3) -> None:
    """Add statements as paragraphs, bullets, numbered steps, labels, or tables."""
    # Tagged step lists: labels become sub-headings, bullets sub-items.
    tagged = numbered and any(st.get("role") for st in statements)
    list_num_id = None
    for st in statements:
        kind = st.get("kind", "paragraph")
        role = st.get("role")
        if not tagged and numbered and st["text"].rstrip().endswith(":"):
            doc.add_paragraph(st["text"])
            numbered = False
            continue
        if kind == "table":
            _add_table(doc, st["text"])
        elif kind == "image":
            doc.add_paragraph(IMAGE_PLACEHOLDER)
        elif tagged and role == "label":
            doc.add_heading(st["text"], level=label_level)
        elif tagged and role == "bullet":
            doc.add_paragraph(st["text"], style="List Bullet")
        elif numbered:
            list_num_id = _number(doc, doc.add_paragraph(st["text"], style="List Number"), list_num_id)
        elif kind == "list_item":
            doc.add_paragraph(st["text"], style="List Bullet")
        else:
            doc.add_paragraph(st["text"])


def _add_hyperlink(paragraph, text: str, url: str) -> None:
    """Append a clickable link whose visible text is meaningful on its own (read aloud by JAWS)."""
    rel_id = paragraph.part.relate_to(url, RT.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), rel_id)
    run = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "0563C1")
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    rpr.extend([color, underline])
    t = OxmlElement("w:t")
    t.text = text
    t.set(qn("xml:space"), "preserve")
    run.extend([rpr, t])
    link.append(run)
    paragraph._p.append(link)


def _add_references(doc, chapter: dict, heading: str) -> None:
    """Add the generated References section: laws with link and status, then documents named but not provided."""
    refs = collect_references(chapter, load_register(), load_documents())
    if not (refs["laws"] or refs["unmatched"] or refs["documents"]):
        return
    doc.add_heading(heading, level=2)
    if refs["laws"] or refs["unmatched"]:
        doc.add_heading(LAWS_HEADING, level=3)
        for law in refs["laws"]:
            para = doc.add_paragraph(style="List Bullet")
            if law.get("url"):
                _add_hyperlink(para, law["citation"], law["url"])
            else:
                para.add_run(law["citation"])
            para.add_run(f". {law['title']}. {law['status_text']}.")
        for cite in refs["unmatched"]:
            doc.add_paragraph(f"{cite}. Not in the authority register; confirm with the agency.", style="List Bullet")
    if refs["documents"]:
        doc.add_heading(DOCUMENTS_HEADING, level=3)
        for item in refs["documents"]:
            para = doc.add_paragraph(style="List Bullet")
            if item.get("url"):
                _add_hyperlink(para, item["name"], item["url"])
                para.add_run(f" ({item['owner']}). Publicly available.")
            else:
                para.add_run(f"{item['name']} ({item['owner']}). Not provided.")


def _add_field(doc, value, required: bool) -> bool:
    """Render one section or field body."""
    if value == "not_applicable":
        doc.add_paragraph(NOT_APPLICABLE_TEXT)
    elif isinstance(value, dict):
        doc.add_paragraph(SHARED_POINTER)
    elif value:
        _add_statements(doc, value)
    elif required:
        doc.add_paragraph(NOT_PROVIDED)
    else:
        return False
    return True


def add_chapter(doc, chapter: dict, template: Template) -> None:
    """Add one chapter (title, draft label, authority line, sections) to an open document."""
    register = {e["id"]: e["citation"] for e in load_register()}
    doc.add_heading(chapter["title"], level=1)
    doc.add_paragraph("DRAFT: advisory only")
    if chapter.get("authority"):
        doc.add_paragraph("Authority: " + "; ".join(register.get(a, a) for a in chapter["authority"]))
    sections = template.part1 if chapter.get("part") == "part1" else template.division
    present = chapter.get("sections", {})
    for sec in sections:
        if sec.id == "references":
            _add_references(doc, chapter, sec.heading)
            continue
        if sec.id == "shared_steps":
            shared = chapter.get("shared_steps") or {}
            if shared:
                doc.add_heading(sec.heading, level=2)
                for statements in shared.values():
                    _add_statements(doc, statements, numbered=True, label_level=3)
            continue
        if sec.id == "processes":
            doc.add_heading(sec.heading, level=2)
            if not chapter.get("processes"):
                doc.add_paragraph(NOT_PROVIDED)
            for proc in chapter.get("processes", []):
                doc.add_heading(proc["name"], level=3)
                for field in template.process_block:
                    value = proc["fields"].get(field.id)
                    if not value and not field.required:
                        continue
                    doc.add_heading(field.heading, level=4)
                    if field.id == "steps" and isinstance(value, list):
                        _add_statements(doc, value, numbered=True, label_level=5)
                    else:
                        _add_field(doc, value, field.required)
            continue
        if sec.id == "extras":
            extras = chapter.get("extras") or []
            if extras:
                doc.add_heading(sec.heading, level=2)
                for extra in extras:
                    doc.add_heading(extra["heading"], level=3)
                    _add_statements(doc, extra["statements"])
            continue
        value = present.get(sec.id)
        if not value and not sec.required:
            continue
        doc.add_heading(sec.heading, level=2)
        _add_field(doc, value, sec.required)


def render_chapter(chapter: dict, template: Template, out: Path) -> None:
    """Write the chapter to a .docx file using real heading and list styles."""
    doc = Document()
    _set_language(doc)
    doc.core_properties.title = chapter["title"]
    add_chapter(doc, chapter, template)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out))


def check_accessibility(path: Path) -> list[str]:
    """Return accessibility problems in a .docx file."""
    doc = Document(str(path))
    issues: list[str] = []
    body = doc.element.body
    cell_paragraphs = [p for t in doc.tables for row in t.rows for c in row.cells for p in c.paragraphs]
    if any(r.font.strike or r.font.double_strike for p in doc.paragraphs + cell_paragraphs for r in p.runs):
        issues.append("strikethrough text")
    if any(not (d.get("descr") or "").strip() for d in body.iter(qn("wp:docPr"))):
        issues.append("image without alt text")
    last = 0
    for p in doc.paragraphs:
        name = p.style.name if p.style is not None else ""
        if name.startswith("Heading "):
            level = int(name.split()[-1])
            if level > last + 1:
                issues.append(f"heading level skipped before \"{p.text}\"")
            last = level
    for table in doc.tables:
        tr_pr = table.rows[0]._tr.trPr
        if tr_pr is None or tr_pr.find(qn("w:tblHeader")) is None:
            issues.append("table without header row")
    lang = doc.styles["Normal"].element.rPr
    if lang is None or lang.find(qn("w:lang")) is None:
        issues.append("document language not set")
    return list(dict.fromkeys(issues))
