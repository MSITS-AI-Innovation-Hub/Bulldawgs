"""Tests for the master template, chapter schema, glossary, and authority register files."""

from pathlib import Path

import yaml

from pi_standardize.template import load_template, validate_chapter

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "template" / "master_template.yaml"
SCHEMA = ROOT / "template" / "chapter.schema.json"


def minimal_chapter(statement=None, field=None):
    stmt = statement or {"id": "s1", "text": "x", "source": "T-0001", "status": "verbatim", "citations": [], "flags": []}
    return {
        "doc_id": "T", "title": "T", "authority": [], "extras": [],
        "sections": {"overview": [stmt]},
        "processes": [{"id": "p", "name": "P", "fields": {"sampling": field if field is not None else [stmt]}}],
    }


def test_template_has_directors_four_items():
    t = load_template(TEMPLATE)
    ids = {s.id for s in t.process_block if s.required}
    assert {"objective", "sampling", "tools", "submission"} <= ids


def test_template_sections_have_guidance():
    t = load_template(TEMPLATE)
    assert all(s.guidance for s in t.part1 + t.division + t.process_block)


def test_valid_chapter_passes():
    assert validate_chapter(minimal_chapter(), SCHEMA) == []


def test_new_statement_without_review_flag_is_invalid():
    st = {"id": "s1", "text": "x", "source": None, "status": "new", "citations": [], "flags": []}
    assert validate_chapter(minimal_chapter(statement=st), SCHEMA)


def test_new_statement_with_review_flag_is_valid():
    st = {"id": "s1", "text": "x", "source": None, "status": "new", "citations": [], "flags": ["needs_agency_review"]}
    assert validate_chapter(minimal_chapter(statement=st), SCHEMA) == []


def test_verbatim_statement_requires_source():
    st = {"id": "s1", "text": "x", "source": None, "status": "verbatim", "citations": [], "flags": []}
    assert validate_chapter(minimal_chapter(statement=st), SCHEMA)


def test_not_applicable_and_ref_fields_are_valid():
    assert validate_chapter(minimal_chapter(field="not_applicable"), SCHEMA) == []
    assert validate_chapter(minimal_chapter(field={"ref": "kickoff"}), SCHEMA) == []


def test_register_marks_200_61_outdated():
    reg = yaml.safe_load((ROOT / "template" / "authority_register.yaml").read_text())
    e = next(x for x in reg if x["id"] == "2-cfr-200-61")
    assert e["status"] == "outdated" and e["replaced_by"] == "2-cfr-200-1"


def test_register_replacements_exist():
    reg = yaml.safe_load((ROOT / "template" / "authority_register.yaml").read_text())
    ids = {x["id"] for x in reg}
    assert all(x["replaced_by"] in ids for x in reg if x["replaced_by"])


def test_introduction_has_audit_types_and_both_parts_have_generated_references():
    t = load_template(TEMPLATE)
    assert "audit_types" in [s.id for s in t.part1]
    for sections in (t.part1, t.division):
        assert sections[-1].id == "references" and sections[-1].generated
