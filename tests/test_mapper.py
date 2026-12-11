"""Tests for the build stage (mapper.py): ranges, provenance, edits, shared steps, mapping errors."""

import pytest

from pi_standardize.mapper import MappingError, build_chapter, expand
from pi_standardize.models import Block
from pi_standardize.template import load_template, validate_chapter

T = load_template()


def blocks(n=8, struck=()):
    return [Block(id=f"T-{i:04d}", doc_id="T", kind="paragraph", level=0, text=f"text {i}", struck=i in struck)
            for i in range(1, n + 1)]


def mapping(**over):
    m = {"doc_id": "T", "title": "Test", "part": "division", "authority": ["state-code-10-20-9"],
         "sections": {"overview": ["T-0001"]}, "processes": [], "exclude": []}
    m.update(over)
    return m


def test_ranges_expand_inclusively():
    assert expand(["T-0002..T-0004", "T-0007"]) == ["T-0002", "T-0003", "T-0004", "T-0007"]


def test_statements_carry_source_ids():
    ch = build_chapter(blocks(), mapping(sections={"overview": ["T-0002..T-0004"]}), T)
    assert [s["source"] for s in ch["sections"]["overview"]] == ["T-0002", "T-0003", "T-0004"]
    assert all(s["status"] == "verbatim" for s in ch["sections"]["overview"])


def test_struck_blocks_never_mapped():
    with pytest.raises(MappingError, match="T-0005 is struck through"):
        build_chapter(blocks(struck={5}), mapping(sections={"overview": ["T-0005"]}), T)


def test_shared_steps_referenced_not_copied():
    procs = [{"id": p, "name": p, "fields": {"steps": {"ref": "kickoff"}}} for p in ("a", "b")]
    ch = build_chapter(blocks(), mapping(shared_steps={"kickoff": ["T-0003..T-0004"]}, processes=procs), T)
    assert list(ch["shared_steps"]) == ["kickoff"]
    assert [p["fields"]["steps"] for p in ch["processes"]] == [{"ref": "kickoff"}, {"ref": "kickoff"}]


def test_unknown_shared_ref_rejected():
    procs = [{"id": "a", "name": "a", "fields": {"steps": {"ref": "missing"}}}]
    with pytest.raises(MappingError, match="missing"):
        build_chapter(blocks(), mapping(processes=procs), T)


def test_edit_keeps_original():
    edits = {"T-0001": {"text": "Edited.", "reason": "tense"}}
    st = build_chapter(blocks(), mapping(), T, edits=edits)["sections"]["overview"][0]
    assert (st["text"], st["status"], st["original_text"]) == ("Edited.", "edited", "text 1")


def test_unmapped_blocks_reported():
    ch = build_chapter(blocks(4, struck={4}), mapping(exclude=["T-0002"]), T)
    assert ch["unmapped"] == ["T-0003"]


def test_unknown_section_rejected():
    with pytest.raises(MappingError, match="not_a_section"):
        build_chapter(blocks(), mapping(sections={"not_a_section": ["T-0001"]}), T)


def test_built_chapter_is_schema_valid():
    procs = [{"id": "a", "name": "A", "fields": {"sampling": ["T-0002"], "escalation": "not_applicable"}}]
    ch = build_chapter(blocks(), mapping(processes=procs, extras=[{"heading": "X", "blocks": ["T-0003"]}]), T)
    assert validate_chapter(ch) == []


def test_step_roles_set_on_statements():
    procs = [{"id": "a", "name": "A", "fields": {"steps": ["T-0001..T-0004"]}}]
    m = mapping(sections={}, processes=procs, step_roles={"label": ["T-0001"], "bullet": ["T-0003..T-0004"]})
    steps = build_chapter(blocks(), m, T)["processes"][0]["fields"]["steps"]
    assert [s.get("role") for s in steps] == ["label", None, "bullet", "bullet"]


def test_unknown_step_role_rejected():
    with pytest.raises(MappingError, match="heading"):
        build_chapter(blocks(), mapping(step_roles={"heading": ["T-0001"]}), T)


def test_generated_references_section_cannot_be_mapped():
    with pytest.raises(MappingError, match="generated"):
        build_chapter(blocks(), mapping(sections={"references": ["T-0001"]}), T)
