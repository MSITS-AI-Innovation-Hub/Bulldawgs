"""Tests for the harmonize stage: citation normalization, glossary rules, idempotence."""

import pytest

from pi_standardize.harmonize import apply_glossary, find_citations, harmonize_chapter, normalize_citation

CASES = [
    ("ST Code 10-20", "State Code Ann. \u00a710-20", None),
    ("ST Code chapter 10-20", "State Code Ann. \u00a710-20", None),
    ("State Code \u00a7 10-20-9", "State Code Ann. \u00a710-20-9", None),
    ("ST Code 10-20-17", "State Code Ann. \u00a710-20-17", None),
    ("CFR \u00a7 200.303", "2 CFR \u00a7200.303", "missing_title_number"),
    ("2 CFR \u00a7200.61", "2 CFR \u00a7200.61", "outdated: removed 2021-02-22"),
    ("2CFR Part 200", "2 CFR Part 200", None),
    ("45 CFR 75.303", "45 CFR \u00a775.303", None),
    ("IIA Standard 1110", "IIA Standard 1110", "reference_only: original agency citation; full standard not supplied"),
    ("IIA Standard ###", "IIA Standard ###", "placeholder"),
    ("eCFR", "eCFR", "not_a_citation"),
    ("POMS DI 30001.001", "SSA POMS DI 30001.001", None),
]

GLOSSARY = {"replacements": [
    {"variant": "Field Service Unit (FSU)", "canonical": "Field Services Unit"},
    {"variant": "State Advisory Counsil", "canonical": "State Advisory Council"},
    {"variant": "FSU", "canonical": "Field Services Unit"},
]}


@pytest.mark.parametrize("raw,normalized,issue", CASES)
def test_normalize_citation(raw, normalized, issue):
    r = normalize_citation(raw)
    assert (r.normalized, r.issue) == (normalized, issue)


def test_find_citations_in_text():
    text = "aligned with ST Code 10-20-17, eCFR, 45 CFR 75.303, and 2CFR Part 200 and CFR \u00a7 200.303."
    assert find_citations(text) == ["ST Code 10-20-17", "eCFR", "45 CFR 75.303", "2CFR Part 200", "CFR \u00a7 200.303"]


def test_glossary_replaces_variant_and_records_change():
    text, changes = apply_glossary("Directed by the State Advisory Counsil SRC", GLOSSARY)
    assert text == "Directed by the State Advisory Council SRC"
    assert changes == ["State Advisory Counsil -> State Advisory Council"]


def test_glossary_whole_word_only():
    text, changes = apply_glossary("Field Services Unit staff and FSU districts", GLOSSARY)
    assert text == "Field Services Unit staff and Field Services Unit districts"
    assert len(changes) == 1


def test_glossary_canonical_unchanged():
    assert apply_glossary("State Advisory Council", GLOSSARY) == ("State Advisory Council", [])


def _chapter(text, status="verbatim"):
    st = {"id": "T-0001", "text": text, "source": "T-0001", "status": status, "original_text": None, "citations": [], "flags": []}
    return {"doc_id": "T", "title": "T", "authority": [], "sections": {"authority": [st]}, "processes": [], "extras": []}


def test_harmonize_chapter_edits_and_flags():
    ch = harmonize_chapter(_chapter("This aligns with IIA Standard 1110 and ST Code 10-20-9."), GLOSSARY)
    st = ch["sections"]["authority"][0]
    assert st["text"] == "This aligns with IIA Standard 1110 and State Code Ann. \u00a710-20-9."
    assert st["status"] == "edited"
    assert st["original_text"] == "This aligns with IIA Standard 1110 and ST Code 10-20-9."
    assert "citation_issue: IIA Standard 1110 -> reference_only: original agency citation; full standard not supplied" in st["flags"]
    assert st["citations"] == ["IIA Standard 1110", "State Code Ann. \u00a710-20-9"]


def test_harmonize_leaves_placeholder_text_and_flags_it():
    st = harmonize_chapter(_chapter("This is in alignment with IIA Standard ###."), GLOSSARY)["sections"]["authority"][0]
    assert st["text"] == "This is in alignment with IIA Standard ###."
    assert st["status"] == "verbatim"
    assert "citation_issue: IIA Standard ### -> placeholder" in st["flags"]


def test_harmonize_is_idempotent():
    once = harmonize_chapter(_chapter("Per ST Code 10-20-9."), GLOSSARY)
    twice = harmonize_chapter(once, GLOSSARY)
    assert once == twice


def test_poms_normalization_is_idempotent():
    once = harmonize_chapter(_chapter("See POMS DI 30001.001."), GLOSSARY)
    assert once["sections"]["authority"][0]["text"] == "See SSA POMS DI 30001.001."
    twice = harmonize_chapter(once, GLOSSARY)
    assert twice["sections"]["authority"][0]["text"] == "See SSA POMS DI 30001.001."


def test_duplicate_citations_each_replaced_once():
    st = harmonize_chapter(_chapter("ST Code 10-20 and again ST Code 10-20."), GLOSSARY)["sections"]["authority"][0]
    assert st["text"] == "State Code Ann. \u00a710-20 and again State Code Ann. \u00a710-20."


def test_bare_cfr_not_replaced_inside_titled():
    st = harmonize_chapter(_chapter("See 2 CFR \u00a7200.303 and CFR \u00a7200.303."), GLOSSARY)["sections"]["authority"][0]
    assert st["text"] == "See 2 CFR \u00a7200.303 and 2 CFR \u00a7200.303."
    assert harmonize_chapter(_chapter(st["text"]), GLOSSARY)["sections"]["authority"][0]["text"] == st["text"]


def test_confirm_with_agency_glossary_entry_is_flagged():
    g = {"replacements": [{"variant": "Old Name", "canonical": "New Name", "flag": "confirm_with_agency"}]}
    st = harmonize_chapter(_chapter("Run by Old Name."), g)["sections"]["authority"][0]
    assert "needs_agency_review: terminology Old Name -> New Name" in st["flags"]


def test_iia_reference_is_preserved_without_recording_a_text_edit():
    chapter = _chapter("This aligns with IIA Standard 1110.")
    once = harmonize_chapter(chapter, GLOSSARY)
    st = once["sections"]["authority"][0]
    assert st["text"] == "This aligns with IIA Standard 1110."
    assert st["status"] == "verbatim"
    assert st["original_text"] is None
    assert st["citations"] == ["IIA Standard 1110"]
    assert "citation_issue: IIA Standard 1110 -> reference_only: original agency citation; full standard not supplied" in st["flags"]
    assert harmonize_chapter(once, GLOSSARY) == once


def test_iia_legacy_supersession_flag_is_removed():
    ch = _chapter("See IIA Standard 1110.")
    ch["sections"]["authority"][0]["flags"] = [
        "citation_issue: IIA Standard 1110 -> superseded: 2025-01-09",
        "needs_agency_review: synthetic review note",
    ]
    statement = harmonize_chapter(ch, GLOSSARY)["sections"]["authority"][0]
    assert statement["text"] == "See IIA Standard 1110."
    assert "needs_agency_review: synthetic review note" in statement["flags"]
    assert any("reference_only:" in flag for flag in statement["flags"])
    assert not any("superseded" in flag or "7.1" in flag for flag in statement["flags"])
