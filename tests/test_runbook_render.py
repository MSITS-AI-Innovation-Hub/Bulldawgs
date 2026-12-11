"""Tests for runbook assembly and HTML / Word rendering (synthetic content)."""
import datetime
import re

import docx

from runbook_service import assemble, render

BRIEF = {"division": "PE", "process": "pe_program_a", "process_title": "Routine Case Review of Program A and Program B",
         "summary": "A routine case review of Program B cases in District 2 is requested.",
         "details": [{"name": "Location", "value": "District 2", "origin": "typed"},
                     {"name": "Requested by", "value": "Auditor", "origin": "typed"}],
         "program": "Program B", "location": "District 2", "period": "", "role": "Auditor"}
MANUAL = [{"id": "M1", "type": "manual", "label": "Program Evaluation > Routine Case Review", "key": "k", "text": "t"},
          {"id": "M2", "type": "manual", "label": "Program Evaluation > Shared Steps", "key": "k2", "text": "t"}]
LAW = [{"id": "L1", "type": "authority", "citation": "State Code Ann. \u00a710-20-9", "url": "https://example.test/a",
        "edition": "2025", "text": "t"},
       {"id": "L2", "type": "authority", "citation": "45 CFR \u00a775.303", "url": None, "edition": "2026-11-09", "text": "t"}]
STEPS = {"prerequisites": [{"text": "Access to the case management system is arranged.", "source": "M1", "quote": "q"}],
         "steps": [{"n": 1, "title": "Selection of the Case Sample", "actor": "Auditor", "timing": "Not stated in the manual",
                    "action": "Cases are selected.", "source": "M1", "quote": "q",
                    "forms": [{"name": "Case Review Instrument", "completed_by": "Auditor", "known": ["Location"]}]},
                   {"n": 2, "title": "Review of Each Case", "actor": "Auditor", "timing": "Not stated in the manual",
                    "action": "Each case is reviewed.", "source": "M1", "quote": "q",
                    "forms": [{"name": "case review instrument", "completed_by": "Auditor", "known": []}]}],
         "gaps": [{"text": "The manual does not state the sample size.", "why": "The workload depends on it."}],
         "dropped": [{"kind": "step"}]}
LAWS = {"requirements": [
    {"step": 1, "text": "The internal auditor shall be independent.", "citation": "State Code Ann. \u00a710-20-9",
     "pinpoint": "(1)", "source": "L1", "quote": "shall be independent"},
    {"step": None, "text": "Procedures shall ensure accurate data collection.", "citation": "45 CFR \u00a775.303",
     "pinpoint": "", "source": "L2", "quote": "procedures to ensure accurate data collection"}], "dropped": []}


def book():
    return assemble.build(BRIEF, STEPS, LAWS, MANUAL, LAW, datetime.date(2026, 11, 14))


def test_title_and_notice():
    rb = book()
    assert rb["title"] == "Runbook: Routine Case Review of Program A and Program B, Program B, District 2"
    assert "DRAFT: advisory only" in rb["notice"] and "November 14, 2026" in rb["notice"] and "Auditor" in rb["notice"]


def test_requirements_attached_and_law_only_step_appended():
    rb = book()
    assert [r["citation"] for r in rb["steps"][0]["required_by"]] == ["State Code Ann. \u00a710-20-9"]
    assert rb["steps"][1]["required_by"] == []
    last = rb["steps"][-1]
    assert last["law_only"] and last["label"] == "Required by law; no procedure in the manual"
    assert last["n"] == 3 and last["required_by"][0]["citation"] == "45 CFR \u00a775.303"
    assert any("45 CFR \u00a775.303" in u["text"] for u in rb["unsettled"])


def test_forms_merged_case_insensitively():
    rb = book()
    assert len(rb["forms"]) == 1
    form = rb["forms"][0]
    assert form["steps"] == [1, 2] and form["status"] == "Not yet provided by the agency"
    assert form["known"] == ["Location: District 2"]


def test_references_only_used_laws_once_plus_manual_basis():
    rb = book()
    assert [r["citation"] for r in rb["references"]["laws"]] == ["State Code Ann. \u00a710-20-9", "45 CFR \u00a775.303"]
    assert "Program Integrity Manual (draft)" in rb["references"]["basis"]
    assert "Routine Case Review" in rb["references"]["basis"]


def test_no_informal_words_in_fixed_text():
    from runbook_service import checks
    rb = book()
    fixed = " ".join([rb["notice"], *[u["text"] for u in rb["unsettled"]], rb["steps"][-1]["title"],
                      rb["references"]["basis"]])
    assert checks.informal(fixed) == []


def test_html_structure():
    page = render.html(book())
    assert page.count("<h1") == 1
    assert len(re.findall(r"<h2", page)) == 7
    assert "What the Agency Must Write First" in page
    assert 'scope="col"' in page
    assert "Required by law; no procedure in the manual" in page
    assert "<script" not in page


def test_html_escapes_text():
    rb = book()
    rb["purpose"] = "<b>bold</b>"
    assert "&lt;b&gt;bold" in render.html(rb)


def test_docx_headings_and_table_header(tmp_path):
    path = tmp_path / "rb.docx"
    render.docx(book(), path)
    doc = docx.Document(path)
    styles = [p.style.name for p in doc.paragraphs if p.style.name.startswith("Heading")]
    assert styles[0] == "Heading 1" and "Heading 2" in styles and "Heading 3" in styles
    assert doc.tables and all(t.rows[0]._tr.trPr is not None and "tblHeader" in t.rows[0]._tr.trPr.xml for t in doc.tables)


def test_docx_tables_have_alt_text_and_law_urls_are_links(tmp_path):
    path = tmp_path / "rb.docx"
    render.docx(book(), path)
    doc = docx.Document(path)
    for table in doc.tables:
        assert "tblCaption" in table._tbl.tblPr.xml and "tblDescription" in table._tbl.tblPr.xml
    links = [rel.target_ref for rel in doc.part.rels.values() if rel.reltype.endswith("/hyperlink")]
    assert links == ["https://example.test/a"]
    linked = next(p for p in doc.paragraphs if "w:hyperlink" in p._p.xml)
    assert "\u00a710-20-9" in linked._p.xml and "https://" not in "".join(r.text for r in linked.runs)

def test_not_provided_manual_sections_become_unsettled():
    manual = [dict(MANUAL[0], text="## Sampling Process\n\nNot provided: input required from the agency.\n\n## Steps\n\n- x"),
              MANUAL[1]]
    rb = assemble.build(BRIEF, STEPS, LAWS, manual, LAW, datetime.date(2026, 11, 14))
    assert any("Sampling Process" in u["text"] and "not provided" in u["text"] for u in rb["unsettled"])
    assert rb["agency_to_supply"][0] == {"text": f'Agency to supply: the "Sampling Process" section of {BRIEF["process_title"]}.',
                                       "kind": "section"}


def test_law_only_step_uses_requirement_title_and_poms_is_labeled_guidance():
    laws = {"requirements": [dict(LAWS["requirements"][1], title="Accurate Data Collection")], "dropped": []}
    law = LAW + [{"id": "L3", "type": "authority", "citation": "SSA POMS DI 30001.001", "url": None, "edition": "", "text": "t"}]
    laws["requirements"].append({"step": 1, "text": "Reviews should be completed.", "citation": "SSA POMS DI 30001.001",
                                 "pinpoint": "", "source": "L3", "quote": "q", "title": ""})
    rb = assemble.build(BRIEF, STEPS, laws, MANUAL, law, datetime.date(2026, 11, 14))
    assert rb["steps"][-1]["title"] == "Accurate Data Collection"
    kinds = {r["citation"]: r["kind"] for r in rb["references"]["laws"]}
    assert kinds["SSA POMS DI 30001.001"] == "SSA program guidance" and kinds["45 CFR §75.303"] == "Law"


def test_model_gap_repeating_a_missing_section_is_merged():
    manual = [dict(MANUAL[0], text="## Sampling Process\n\nNot provided: input required from the agency.\n"), MANUAL[1]]
    st = dict(STEPS, gaps=[{"text": "The manual does not state the sampling process for this review.", "why": "x"},
                           {"text": "The manual does not state the sample size.", "why": "y"}])
    rb = assemble.build(BRIEF, st, LAWS, manual, LAW, datetime.date(2026, 11, 14))
    texts = [u["text"] for u in rb["unsettled"]]
    assert texts[0] == 'The manual section "Sampling Process" for this process is not provided (input required from the agency).'
    assert not any("sampling process for this review" in t for t in texts)
    assert any("sample size" in t for t in texts)


def test_law_only_step_text_not_repeated_and_unsettled_combined():
    laws = {"requirements": [dict(LAWS["requirements"][1]),
                             dict(LAWS["requirements"][0], step=None, title="Independence")], "dropped": []}
    rb = assemble.build(BRIEF, STEPS, laws, MANUAL, LAW, datetime.date(2026, 11, 14))
    lines = [u["text"] for u in rb["unsettled"] if "no procedure" in u["text"]]
    assert len(lines) == 1 and "Steps 3 and 4" in lines[0]
    page = render.html(rb)
    assert page.count("Procedures shall ensure accurate data collection.") == 1


def test_edited_version_renders_labels_notes_and_version_line_in_html_and_word(tmp_path):
    import docx as _docx
    from runbook_service import editing
    from tests.test_runbook_editing import base
    rb = base()
    steps = [dict(s) for s in rb["steps"]]
    steps[1] = {**steps[1], "action": "Each selected case is reviewed in full."}
    steps.insert(2, {"title": "Closing Summary", "action": "A closing summary is sent to the Director."})
    steps[0] = {**steps[0], "required_by": [{**steps[0]["required_by"][0], "note": "Independence is confirmed yearly."}]}
    new, _ = editing.apply(rb, {"steps": steps, "forms": [{"name": "Case Review Instrument", "note": "Use the 2026 form."}]})
    new["version"] = {"version": 2, "saved": "2026-11-22T15:00:00+00:00", "saved_by": "jdoe", "review_status": "reviewed"}
    page = render.html(new)
    for text in ("Version 2, saved November 22, 2026 by jdoe. Status: Reviewed.", "(Edited by staff)",
                 "(Added by staff)", "Manual source as generated: &ldquo;reviews each case&rdquo;",
                 "Staff note: Independence is confirmed yearly.", '<th scope="col">Staff note</th>', "Use the 2026 form."):
        assert text in page, text
    render.docx(new, tmp_path / "v2.docx")
    doc = _docx.Document(str(tmp_path / "v2.docx"))
    body = "\n".join(p.text for p in doc.paragraphs)
    assert "Version 2, saved November 22, 2026 by jdoe. Status: Reviewed." in body
    assert "Step 2. Case Review (Edited by staff)" in body and "Step 3. Closing Summary (Added by staff)" in body
    assert "Staff note: Independence is confirmed yearly." in body
    assert [c.text for c in doc.tables[-1].rows[0].cells][-1] == "Staff note"
    heading = next(p for p in doc.paragraphs if p.text.startswith("Step 3."))
    assert heading.style.name == "Heading 3"
