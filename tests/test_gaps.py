"""Tests for the report stage (gaps.py): every gap kind and the Markdown report."""

from pi_standardize.gaps import find_gaps, render_gap_report
from pi_standardize.models import Block, Gap
from pi_standardize.template import load_template

T = load_template()


def st(text="x", source="T-0001", flags=None, kind="paragraph"):
    return {"id": source, "text": text, "kind": kind, "source": source, "status": "verbatim",
            "original_text": None, "citations": [], "flags": flags or []}


def chapter(**over):
    full = {k.id: [st()] for k in T.division if k.required and k.id != "processes"}
    proc_fields = {f.id: [st()] for f in T.process_block if f.required}
    ch = {"doc_id": "T", "title": "T", "part": "division", "authority": [], "sections": full,
          "processes": [{"id": "p", "name": "Review P", "fields": proc_fields}], "extras": []}
    ch.update(over)
    return ch


def kinds(gaps):
    return [g.kind for g in gaps]


def test_complete_chapter_has_no_gaps():
    assert find_gaps(chapter(), T, []) == []


def test_missing_required_process_field_is_gap():
    ch = chapter()
    del ch["processes"][0]["fields"]["sampling"]
    gaps = find_gaps(ch, T, [])
    assert kinds(gaps) == ["missing_required"]
    assert gaps[0].location == "Processes > Review P > Sampling Process"


def test_missing_optional_field_is_not_gap():
    ch = chapter()
    assert "escalation" not in ch["processes"][0]["fields"]
    assert find_gaps(ch, T, []) == []


def test_not_applicable_is_not_a_gap():
    ch = chapter()
    ch["processes"][0]["fields"]["sampling"] = "not_applicable"
    assert find_gaps(ch, T, []) == []


def test_missing_required_section_is_gap():
    ch = chapter()
    del ch["sections"]["training"]
    assert find_gaps(ch, T, [])[0].location == "Training"


def test_placeholder_detected():
    ch = chapter()
    ch["sections"]["authority"] = [st("Aligns with IIA Standard ###.", flags=["citation_issue: IIA Standard ### -> placeholder"])]
    assert kinds(find_gaps(ch, T, [])) == ["placeholder"]


def test_incomplete_colon_entry_is_placeholder():
    ch = chapter()
    ch["sections"]["overview"] = [st("Quality Assurance:")]
    assert kinds(find_gaps(ch, T, [])) == ["placeholder"]


def test_struck_blocks_listed():
    struck = Block(id="T-0009", doc_id="T", kind="paragraph", level=0, text="old text", struck=True)
    gaps = find_gaps(chapter(), T, [struck])
    assert [(g.kind, g.location) for g in gaps] == [("struck_text", "T-0009")]


def test_citation_issue_surfaces():
    ch = chapter()
    ch["sections"]["authority"] = [st(flags=["citation_issue: IIA Standard 1110 -> reference_only: original agency citation; full standard not supplied"])]
    assert kinds(find_gaps(ch, T, [])) == ["citation_issue"]


def test_image_without_alt_text_is_gap():
    img = Block(id="T-0005", doc_id="T", kind="image", level=0, text="", has_alt_text=False)
    assert kinds(find_gaps(chapter(), T, [img])) == ["needs_alt_text"]


def test_extras_review_flag_is_gap():
    ch = chapter(extras=[{"heading": "Admin", "flags": ["recommend_reference_to_agency_policy_manual"], "statements": [st()]}])
    assert kinds(find_gaps(ch, T, [])) == ["needs_agency_review"]


def test_manual_contradictions_included():
    gaps = find_gaps(chapter(), T, [], contradictions=[{"doc_id": "T", "location": "Sampling", "detail": "1-10 vs 1-2"}])
    assert kinds(gaps) == ["contradiction"]


def test_report_groups_by_document():
    report = render_gap_report([Gap("PE", "Training", "missing_required", "x"), Gap("DIR", "Objectives", "struck_text", "y")])
    assert report.index("## DIR") < report.index("## PE")
    assert "| Training | missing_required | x |" in report


def test_colon_entry_followed_by_description_is_not_gap():
    ch = chapter()
    ch["sections"]["overview"] = [st("Program Evaluation:", "T-0001"), st("Reviews casework for accuracy.", "T-0002")]
    assert find_gaps(ch, T, []) == []


def test_author_note_is_placeholder():
    ch = chapter()
    ch["sections"]["overview"] = [st("Reports to the Board and SRC. (break each of these down)")]
    assert kinds(find_gaps(ch, T, [])) == ["placeholder"]


def test_section_location_uses_heading():
    ch = chapter()
    ch["sections"]["authority"] = [st(flags=["citation_issue: IIA Standard 1110 -> reference_only: original agency citation; full standard not supplied"])]
    assert find_gaps(ch, T, [])[0].location == "Authority"


def test_needs_agency_review_flag_is_gap():
    ch = chapter()
    ch["sections"]["overview"] = [st(flags=["needs_agency_review: terminology Old -> New"])]
    assert kinds(find_gaps(ch, T, [])) == ["needs_agency_review"]


def test_edited_statement_is_listed():
    ch = chapter()
    ch["sections"]["overview"] = [st(flags=["edit: tense"])]
    gaps = find_gaps(ch, T, [])
    assert kinds(gaps) == ["edited_text"]
    assert gaps[0].detail == "T-0001: tense"


def test_unmapped_blocks_are_listed():
    gaps = find_gaps(chapter(unmapped=["T-0007"]), T, [])
    assert [(g.kind, g.location) for g in gaps] == [("unmapped_source", "T-0007")]
