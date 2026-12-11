"""Tests for the combined manual."""

import yaml
from docx import Document
from docx.oxml.ns import qn

from pi_standardize import cli
from pi_standardize.manual import MANUAL_TITLE, render_manual
from pi_standardize.render_docx import check_accessibility
from pi_standardize.template import load_template
from tests.test_gaps import chapter

T = load_template()


def intro():
    return {"doc_id": "DIR", "title": "Introduction to Program Integrity", "part": "part1", "authority": [],
            "sections": {}, "processes": [], "extras": []}


def chapters():
    return [intro(), chapter(doc_id="PE", title="Program Evaluation"), chapter(doc_id="IA", title="Internal Audit")]


def test_manual_has_title_toc_and_chapters_in_order(tmp_path):
    out = tmp_path / "m.docx"
    render_manual(chapters(), T, out)
    doc = Document(out)
    s = [(p.style.name, p.text) for p in doc.paragraphs]
    assert s[0] == ("Title", MANUAL_TITLE)
    assert doc.core_properties.title == MANUAL_TITLE
    h1 = [t for name, t in s if name == "Heading 1"]
    assert h1 == ["Introduction to Program Integrity", "Program Evaluation", "Internal Audit"]
    instr = [e.text for e in doc.element.body.iter(qn("w:instrText"))]
    assert any(t.strip().startswith("TOC") for t in instr)


def test_manual_asks_word_to_refresh_toc_and_breaks_pages(tmp_path):
    out = tmp_path / "m.docx"
    render_manual(chapters(), T, out)
    doc = Document(out)
    assert doc.settings.element.find(qn("w:updateFields")).get(qn("w:val")) == "true"
    breaks = [b for b in doc.element.body.iter(qn("w:br")) if b.get(qn("w:type")) == "page"]
    assert len(breaks) == 3


def test_manual_passes_accessibility_check(tmp_path):
    out = tmp_path / "m.docx"
    render_manual(chapters(), T, out)
    assert check_accessibility(out) == []


def test_cli_manual_writes_file_in_source_order(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "content" / "chapters").mkdir(parents=True)
    for ch in reversed(chapters()):
        (tmp_path / "content" / "chapters" / f"{ch['doc_id']}.yaml").write_text(yaml.safe_dump(ch))
    cli.main(["manual"])
    out = tmp_path / "content" / "out" / "Program_Integrity_Manual.docx"
    h1 = [p.text for p in Document(out).paragraphs if p.style.name == "Heading 1"]
    assert h1 == ["Introduction to Program Integrity", "Program Evaluation", "Internal Audit"]
