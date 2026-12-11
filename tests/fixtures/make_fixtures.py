"""Build synthetic .docx files at test time. No agency content."""

from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from PIL import Image


def make_fixture_docx(tmp_path: Path) -> Path:
    """Write a synthetic draft with headings, lists, a table, strike, and an image."""
    doc = Document()
    doc.add_heading("Synthetic Procedure", level=1)
    doc.add_heading("Sampling", level=2)
    doc.add_paragraph("Six cases are chosen at random.")
    struck = doc.add_paragraph().add_run("This sentence was deleted by the author.")
    struck.font.strike = True
    for text in ["1. Call the primary number.", "2. Record the result.", "1. Leave a voicemail."]:
        doc.add_paragraph(text, style="List Number")
    table = doc.add_table(rows=2, cols=2)
    for r, row in enumerate([["Status", "Count"], ["Eligible", "2"]]):
        for c, val in enumerate(row):
            table.cell(r, c).text = val
    img_path = tmp_path / "pixel.png"
    Image.new("RGB", (4, 4), "white").save(img_path)
    doc.add_paragraph().add_run().add_picture(str(img_path))
    out = tmp_path / "fixture.docx"
    doc.save(out)
    return out


def make_partial_strike_docx(tmp_path: Path) -> Path:
    """Write a draft with one paragraph that is only partly struck through."""
    doc = Document()
    p = doc.add_paragraph()
    p.add_run("Keep this part. ")
    gone = p.add_run("Remove this part.")
    gone.font.strike = True
    out = tmp_path / "partial.docx"
    doc.save(out)
    return out


def add_alt_text(path: Path, text: str) -> None:
    """Set the alt text of every image in a .docx file."""
    doc = Document(path)
    for el in doc.element.body.iter(qn("wp:docPr")):
        el.set("descr", text)
    doc.save(path)


def make_hyperlink_docx(tmp_path: Path) -> Path:
    """Write a draft whose paragraph contains hyperlink text."""
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.oxml import OxmlElement

    doc = Document()
    p = doc.add_paragraph()
    p.add_run("See POMS ")
    r_id = p.part.relate_to("https://example.org/poms", RT.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), r_id)
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "DI 23030.001"
    run.append(text)
    link.append(run)
    p._p.append(link)
    p.add_run(" for details.")
    out = tmp_path / "link.docx"
    doc.save(out)
    return out


def make_strike_variants_docx(tmp_path: Path) -> Path:
    """Write a draft with double strike, style strike, and strike in a table."""
    doc = Document()
    p = doc.add_paragraph()
    p.add_run("Double struck text.").font.double_strike = True
    table = doc.add_table(rows=1, cols=1)
    cell_p = table.cell(0, 0).paragraphs[0]
    cell_p.add_run("Kept cell text. ")
    cell_p.add_run("Struck cell text.").font.strike = True
    out = tmp_path / "variants.docx"
    doc.save(out)
    return out
