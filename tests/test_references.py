"""Tests for references.py: laws and documents collected for a chapter's References section."""

from pi_standardize.references import collect_references, load_documents
from pi_standardize.template import load_register

REGISTER = [
    {"id": "law-a", "citation": "2 CFR \u00a7200.303", "title": "Internal controls", "url": "https://x/a", "status": "current", "replaced_by": None},
    {"id": "law-old", "citation": "2 CFR \u00a7200.61", "title": "Old", "url": "https://x/a", "status": "outdated", "replaced_by": "law-a"},
    {"id": "poms", "citation": "SSA POMS DI 30001.001", "title": "QA", "url": "https://x/p", "status": "current", "replaced_by": None},
    {"id": "privacy", "citation": "5 U.S.C. \u00a7552a", "title": "Privacy Act", "url": "https://x/pa", "status": "current", "replaced_by": None, "cited_in": ["T"]},
]
DOCUMENTS = [
    {"id": "d1", "name": "Case Review Manual", "owner": "Agency", "url": None, "cited_in": ["T"], "sources": ["T-0003"]},
    {"id": "d2", "name": "Other Manual", "owner": "Agency", "url": None, "cited_in": ["Z"], "sources": ["Z-0001"]},
]


def st(citations):
    return {"id": "s", "text": "x", "source": "T-0001", "status": "verbatim", "citations": citations, "flags": []}


def chapter(authority=(), citations=(), proc_authority=()):
    return {"doc_id": "T", "authority": list(authority), "sections": {"overview": [st(list(citations))]},
            "processes": [{"id": "p", "name": "P", "authority": list(proc_authority), "fields": {}}], "extras": []}


def ids(refs):
    return [e["id"] for e in refs["laws"]]


def test_laws_come_from_authority_lines_citations_and_cited_in():
    refs = collect_references(chapter(authority=["law-a"], proc_authority=["poms"]), REGISTER, DOCUMENTS)
    assert ids(refs) == ["law-a", "poms", "privacy"]


def test_each_law_listed_once():
    refs = collect_references(chapter(authority=["law-a"], citations=["2 CFR \u00a7200.303"]), REGISTER, DOCUMENTS)
    assert ids(refs).count("law-a") == 1


def test_poms_section_matches_its_series_entry():
    refs = collect_references(chapter(citations=["SSA POMS DI 30001.800"]), REGISTER, DOCUMENTS)
    assert "poms" in ids(refs)


def test_citation_not_in_register_is_reported_not_dropped():
    refs = collect_references(chapter(citations=["34 CFR \u00a7999.1"]), REGISTER, DOCUMENTS)
    assert refs["unmatched"] == ["34 CFR \u00a7999.1"]


def test_outdated_entry_names_its_replacement():
    refs = collect_references(chapter(authority=["law-old"]), REGISTER, DOCUMENTS)
    old = next(e for e in refs["laws"] if e["id"] == "law-old")
    assert old["status_text"] == "Outdated; replaced by 2 CFR \u00a7200.303"


def test_documents_filtered_by_chapter():
    refs = collect_references(chapter(), REGISTER, DOCUMENTS)
    assert [d["id"] for d in refs["documents"]] == ["d1"]


def test_real_registers_are_consistent():
    register = load_register()
    reg_ids = {e["id"] for e in register}
    docs = load_documents()
    assert any(e["id"] == "2-cfr-200" for e in register)
    assert len({d["id"] for d in docs}) == len(docs)
    for d in docs:
        assert d["name"] and d["owner"] and d["cited_in"] and d["sources"]
        assert set(d["cited_in"]) <= {"DIR", "PE", "QA", "IA", "CR"}
        assert all(s.split("-")[0] in d["cited_in"] for s in d["sources"])
    assert all(e["replaced_by"] in reg_ids for e in register if e["replaced_by"])


def test_original_iia_references_have_no_inferred_replacement_or_currency():
    register = load_register()
    assert not any(e["id"] in {"iia-gias-7-1", "iia-gias-domain-2"} for e in register)
    refs = collect_references(chapter(authority=["iia-1110", "iia-code-of-ethics-2017"]), register, [])
    assert [e["citation"] for e in refs["laws"]] == ["IIA Standard 1110", "IIA Code of Ethics"]
    for entry in refs["laws"]:
        assert entry["status"] == "reference_only"
        assert entry["replaced_by"] is None and entry["url"] is None
        assert entry["status_text"] == "Original agency reference; full text not supplied"
