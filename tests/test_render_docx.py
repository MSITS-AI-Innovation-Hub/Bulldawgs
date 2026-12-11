"""Tests for the render stage: heading levels, numbering, tables, language, accessibility check."""

from docx import Document

from pi_standardize.render_docx import NOT_PROVIDED, check_accessibility, render_chapter
from pi_standardize.template import load_template
from tests.fixtures.make_fixtures import add_alt_text, make_fixture_docx
from tests.test_gaps import chapter, st

T = load_template()


def styles(path):
    return [(p.style.name, p.text) for p in Document(path).paragraphs]


def test_missing_required_renders_exact_text(tmp_path):
    ch = chapter()
    del ch["processes"][0]["fields"]["sampling"]
    render_chapter(ch, T, tmp_path / "x.docx")
    assert NOT_PROVIDED == "Not provided: input required from the agency"
    assert NOT_PROVIDED in [t for _, t in styles(tmp_path / "x.docx")]


def test_headings_use_heading_styles(tmp_path):
    render_chapter(chapter(), T, tmp_path / "x.docx")
    s = styles(tmp_path / "x.docx")
    assert ("Heading 1", "T") in s
    assert ("Heading 2", "Overview and Role") in s
    assert ("Heading 3", "Review P") in s
    assert ("Heading 4", "Sampling Process") in s


def test_steps_use_numbered_list(tmp_path):
    ch = chapter()
    ch["processes"][0]["fields"]["steps"] = [st("Call the member.", kind="list_item")]
    render_chapter(ch, T, tmp_path / "x.docx")
    assert ("List Number", "Call the member.") in styles(tmp_path / "x.docx")


def test_shared_ref_renders_pointer(tmp_path):
    ch = chapter(shared_steps={"kickoff": [st("Email the team.", kind="list_item")]})
    ch["processes"][0]["fields"]["steps"] = {"ref": "kickoff"}
    render_chapter(ch, T, tmp_path / "x.docx")
    s = styles(tmp_path / "x.docx")
    assert ("Heading 2", "Steps Common to All Reviews") in s
    assert any(t == "See Steps Common to All Reviews." for _, t in s)


def test_draft_label_present(tmp_path):
    render_chapter(chapter(), T, tmp_path / "x.docx")
    assert "DRAFT: advisory only" in [t for _, t in styles(tmp_path / "x.docx")]


def test_table_has_header_row(tmp_path):
    ch = chapter()
    ch["sections"]["overview"] = [st("Status | Count\nEligible | 2", kind="table")]
    render_chapter(ch, T, tmp_path / "x.docx")
    assert check_accessibility(tmp_path / "x.docx") == []


def test_language_is_en_us(tmp_path):
    render_chapter(chapter(), T, tmp_path / "x.docx")
    assert Document(tmp_path / "x.docx").core_properties.language == "en-US"


def test_accessibility_check_fails_on_missing_alt(tmp_path):
    issues = check_accessibility(make_fixture_docx(tmp_path))
    assert "image without alt text" in issues
    assert "strikethrough text" in issues


def test_accessibility_check_accepts_alt_text(tmp_path):
    path = make_fixture_docx(tmp_path)
    add_alt_text(path, "Survey form screenshot")
    assert "image without alt text" not in check_accessibility(path)


def test_accessibility_check_passes_clean_render(tmp_path):
    render_chapter(chapter(), T, tmp_path / "ok.docx")
    assert check_accessibility(tmp_path / "ok.docx") == []


def test_lead_in_in_steps_renders_paragraph_then_bullets(tmp_path):
    ch = chapter()
    ch["processes"][0]["fields"]["steps"] = [
        st("Send an email. This communication includes:", "T-0001", kind="list_item"),
        st("Begin date", "T-0002", kind="list_item"),
    ]
    render_chapter(ch, T, tmp_path / "x.docx")
    s = styles(tmp_path / "x.docx")
    assert ("Normal", "Send an email. This communication includes:") in s
    assert ("List Bullet", "Begin date") in s


def _num_id(p):
    ppr = p._p.pPr
    return ppr.numPr.numId.val if ppr is not None and ppr.numPr is not None else None


def test_each_step_list_restarts_numbering(tmp_path):
    ch = chapter()
    ch["processes"][0]["fields"]["steps"] = [st("A1", "T-0001", kind="list_item"), st("A2", "T-0002", kind="list_item")]
    ch["processes"].append({"id": "q", "name": "Review Q", "fields": dict(ch["processes"][0]["fields"])})
    ch["processes"][1]["fields"]["steps"] = [st("B1", "T-0003", kind="list_item")]
    render_chapter(ch, T, tmp_path / "x.docx")
    paras = {p.text: p for p in Document(tmp_path / "x.docx").paragraphs}
    assert _num_id(paras["A1"]) == _num_id(paras["A2"])
    assert _num_id(paras["A1"]) != _num_id(paras["B1"])


def test_step_roles_render_labels_bullets_and_numbers(tmp_path):
    ch = chapter()
    ch["processes"][0]["fields"]["steps"] = [
        dict(st("Preparation", "T-0001"), role="label"),
        st("Build the list. It includes:", "T-0002"),
        dict(st("Name", "T-0003"), role="bullet"),
        st("Call the member.", "T-0004"),
    ]
    render_chapter(ch, T, tmp_path / "x.docx")
    s = styles(tmp_path / "x.docx")
    assert ("Heading 5", "Preparation") in s
    assert ("List Number", "Build the list. It includes:") in s
    assert ("List Bullet", "Name") in s
    assert ("List Number", "Call the member.") in s
    assert check_accessibility(tmp_path / "x.docx") == []


def test_empty_optional_field_renders_no_heading(tmp_path):
    ch = chapter()
    ch["processes"][0]["fields"]["escalation"] = []
    ch["sections"]["roles"] = []
    render_chapter(ch, T, tmp_path / "x.docx")
    texts = [t for _, t in styles(tmp_path / "x.docx")]
    assert "Escalation" not in texts
    assert "Roles and Responsibilities" not in texts


def test_references_section_lists_laws_with_links_and_documents(tmp_path):
    ch = chapter(authority=["2-cfr-200-303", "state-admin-rule-9"])
    render_chapter(ch, T, tmp_path / "x.docx")
    doc = Document(tmp_path / "x.docx")
    s = [(p.style.name, p.text) for p in doc.paragraphs]
    assert ("Heading 2", "References") in s
    assert ("Heading 3", "Laws and Standards") in s
    assert any(t.startswith("2 CFR §200.303") and "Current" in t for _, t in s)
    assert any(t.startswith("State Admin. Code R. 1-9") and "Not publicly available" in t for _, t in s)
    urls = [r.target_ref for r in doc.part.rels.values() if r.reltype.endswith("/hyperlink")]
    assert "https://www.ecfr.gov/current/title-2/section-200.303" in urls
    assert s[-1][0] != "Heading 3"
    assert check_accessibility(tmp_path / "x.docx") == []


def test_references_lists_named_documents_as_not_provided(tmp_path):
    ch = chapter(doc_id="PE")
    render_chapter(ch, T, tmp_path / "x.docx")
    s = styles(tmp_path / "x.docx")
    assert ("Heading 3", "Documents Named but Not Provided") in s
    assert any("Case Review Instrument" in t and t.endswith("Not provided.") for _, t in s)


def test_rendered_iia_reference_preserves_source_without_replacement(tmp_path):
    import zipfile
    ch = chapter(authority=["iia-1110"])
    output = tmp_path / "iia-source-only.docx"
    render_chapter(ch, T, output)
    text = "\n".join(p.text for p in Document(output).paragraphs)
    assert "IIA Standard 1110" in text
    assert "Original agency reference; full text not supplied" in text
    assert not any(value in text for value in ("7.1", "replaced by", "Outdated", "superseded"))
    with zipfile.ZipFile(output) as archive:
        assert b"2024-standards" not in archive.read("word/_rels/document.xml.rels")
