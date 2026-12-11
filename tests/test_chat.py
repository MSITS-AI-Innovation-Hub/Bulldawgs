"""Tests for the chat service (synthetic evidence)."""
import json
import pytest
from chat_service.service import ChatError, chat, source_key, validate_request


class FakeBackend:
    bucket = "test-bucket"
    generation_enabled = True
    generated = False

    def __init__(self):
        self.rows = [{"documentId": "s3://test-bucket/retrieval/dev/manual/TEST.md",
                      "content": {"text": "The test checklist has three synthetic items."},
                      "metadata": {"has_review_notes": "true", "source_document": "Test", "section": "Checklist"}}]
        self.output = {"answer": "The test checklist has three items. [S1]", "citation_ids": ["S1"], "evidence_quotes": {"S1": ["three synthetic items"]}, "status": "answered"}
        self.inputs = []

    def retrieve(self, question, division):
        return self.rows

    def review_notes(self, key):
        return "Synthetic unresolved discrepancy: another test copy lists four items."

    def check_input(self, text):
        self.inputs.append(text)

    def check_output(self, question, context, answer):
        self.checked = answer

    def generate(self, system, question, context):
        self.generated = True
        return json.dumps(self.output)


@pytest.mark.parametrize("payload", [None, [], {}, {"question": ""}, {"question": "x" * 1001},
    {"question": "x", "extra": 1}, {"question": "x", "division": "unknown"},
    {"question": "x", "mode": "unknown"}, {"question": "x\x00"}])
def test_invalid_requests(payload):
    with pytest.raises(ChatError) as error:
        validate_request(payload)
    assert error.value.status == 400


@pytest.mark.parametrize("uri", ["s3://other/retrieval/dev/manual/a.md", "https://evil.example/a.md",
    "s3://test-bucket/content/sources/a.md", "s3://test-bucket/retrieval/dev/manual/../a.md"])
def test_source_location_allowlist(uri):
    with pytest.raises(ChatError):
        source_key(uri, "test-bucket")


def test_grounded_answer_checks_context_and_preserves_notes():
    backend = FakeBackend()
    result = chat({"question": "How many test items?"}, backend)
    assert result["generated"] and result["draft"]
    assert result["answer"] == backend.checked
    assert "unresolved discrepancy" in result["citations"][0]["review_notes"]
    assert len(backend.inputs) == 2


def test_disabled_generation_never_calls_model():
    backend = FakeBackend()
    backend.generation_enabled = False
    with pytest.raises(ChatError) as error:
        chat({"question": "Test?"}, backend)
    assert error.value.code == "GENERATION_UNAVAILABLE"
    assert not backend.generated
    result = chat({"question": "Test?", "mode": "evidence"}, backend)
    assert result["status"] == "retrieval_only" and not result["generated"]


@pytest.mark.parametrize("change", [
    {"citation_ids": ["S999"]}, {"answer": "An unsupported citation. [S2]"},
    {"answer": "No citation."}, {"citation_ids": []}, {"status": "approved"},
    {"answer": "Click https://evil.example [S1]"}, {"answer": "x" * 3501}])
def test_invalid_generated_answers_are_not_returned(change):
    backend = FakeBackend()
    backend.output.update(change)
    with pytest.raises(ChatError) as error:
        chat({"question": "Test?"}, backend)
    assert error.value.code == "INVALID_MODEL_RESPONSE"


def test_guardrail_failure_does_not_return_answer():
    backend = FakeBackend()
    def blocked(*args):
        raise ChatError(422, "GUARDRAIL_BLOCKED", "Blocked")
    backend.check_output = blocked
    with pytest.raises(ChatError) as error:
        chat({"question": "Test?"}, backend)
    assert error.value.status == 422


def test_no_evidence_is_explicit():
    backend = FakeBackend()
    backend.rows = []
    result = chat({"question": "Test?"}, backend)
    assert result["status"] == "insufficient_evidence" and not backend.generated


def test_citation_retains_recorded_dates_and_currency_limitations():
    backend = FakeBackend()
    backend.rows[0]["metadata"].update(edition_as_displayed="2025", currency_status="not_certified_current")
    result = chat({"question": "Test?", "mode": "evidence"}, backend)
    assert result["citations"][0]["metadata"]["edition_as_displayed"] == "2025"
    assert result["citations"][0]["metadata"]["currency_status"] == "not_certified_current"


def test_insufficient_response_uses_fixed_message():
    backend = FakeBackend()
    backend.output = {"answer": "An arbitrary claim", "citation_ids": [], "evidence_quotes": {}, "status": "insufficient_evidence"}
    result = chat({"question": "Test?"}, backend)
    assert "arbitrary" not in result["answer"] and not result["generated"]


@pytest.mark.parametrize("fence", ["```json\n{}\n```", "```\n{}\n```", " {} "])
def test_response_accepts_one_enclosing_json_fence(fence):
    from chat_service.service import validate_answer
    raw = json.dumps({"answer": "Three items [S1].", "citation_ids": ["S1"], "evidence_quotes": {"S1": ["Three items"]}, "status": "answered"})
    assert validate_answer(fence.format(raw), [{"id": "S1", "excerpt": "Three items"}])["citation_ids"] == ["S1"]


def test_response_drops_only_known_unused_citations():
    from chat_service.service import validate_answer
    raw = json.dumps({"answer": "Three items [S1].", "citation_ids": ["S1", "S2"], "evidence_quotes": {"S1": ["Three items"]}, "status": "answered"})
    assert validate_answer(raw, [{"id": "S1", "excerpt": "Three items"}, {"id": "S2", "excerpt": "Other"}])["citation_ids"] == ["S1"]
    with pytest.raises(ChatError):
        validate_answer(raw, [{"id": "S1", "excerpt": "Three items"}])


@pytest.mark.parametrize("template", ["Here is the answer: {}", "```json\n{}\n``` trailing prose"])
def test_response_rejects_prose_outside_json(template):
    from chat_service.service import validate_answer
    raw = json.dumps({"answer": "Three items [S1].", "citation_ids": ["S1"], "evidence_quotes": {"S1": ["Three items"]}, "status": "answered"})
    with pytest.raises(ChatError):
        validate_answer(template.format(raw), [{"id": "S1", "excerpt": "Three items"}])


def test_returns_only_verified_quotes_with_document_and_section_name():
    backend = FakeBackend()
    backend.rows[0]["metadata"].update(source_document="Program Evaluation", section="Processes > Routine Case Review of Program A and Program B")
    result = chat({"question": "How many?"}, backend)
    citation = result["citations"][0]
    assert citation["label"] == "Program Evaluation — Processes > Routine Case Review of Program A and Program B"
    assert citation["quotes"] == ["The test checklist has three synthetic items."]
    assert citation["excerpt"] == "The test checklist has three synthetic items."
    assert "The test checklist" in backend.inputs[1]  # full context still checked


@pytest.mark.parametrize("quotes", [None, {}, {"S1": []}, {"S1": ["Invented quotation"]},
    {"S1": ["four synthetic items"]}, {"S1": ["x" * 601]}, {"S1": [42]},
    {"S999": ["three synthetic items"]}])
def test_rejects_missing_or_altered_quotes(quotes):
    backend = FakeBackend()
    backend.output["evidence_quotes"] = quotes
    with pytest.raises(ChatError) as error:
        chat({"question": "How many?"}, backend)
    assert error.value.code == "INVALID_MODEL_RESPONSE"


def test_authority_quotes_keep_statutory_citation_and_public_link():
    backend = FakeBackend()
    backend.rows[0]["documentId"] = "s3://test-bucket/retrieval/dev/authority/TEST.md"
    backend.rows[0]["metadata"] = {"citation": "Synthetic Code § 1", "source_url": "https://example.org/code/1"}
    citation = chat({"question": "How many?"}, backend)["citations"][0]
    assert citation["type"] == "authority"
    assert citation["label"] == "Synthetic Code § 1"
    assert citation["url"] == "https://example.org/code/1"
    assert citation["quotes"] == ["The test checklist has three synthetic items."]


def test_explicit_cfr_section_replaces_neighboring_passages_without_duplicates():
    backend = FakeBackend()
    row = backend.rows[0]
    row["documentId"] = "s3://test-bucket/retrieval/dev/authority/part-200.md"
    row["metadata"] = {"citation": "2 CFR Part 200", "source_url": "https://example.org/part200"}
    row["content"]["text"] = "§ 200.300 Neighboring section with only a passing mention of 200.303."
    backend.rows = [row, row]
    calls = []
    def section(key, number):
        calls.append((key, number))
        return "§ 200.303 Internal controls.\n(a) Establish synthetic controls."
    backend.authority_section = section
    result = chat({"question": "What does 2 CFR 200.303(a) say?", "mode": "evidence"}, backend)
    assert len(calls) == 1 and calls[0][1] == "200.303"
    assert len(result["citations"]) == 1
    assert result["citations"][0]["label"] == "2 CFR § 200.303"
    assert "Establish synthetic controls" in result["citations"][0]["excerpt"]
    assert "Neighboring section" not in result["citations"][0]["excerpt"]


def test_cfr_section_boundaries_and_missing_section():
    from chat_service.service import extract_authority_section
    text = "Reference to § 200.303 in a sentence.\n§ 200.302 Other heading.\nOther.\n§ 200.303 Internal controls.\n(a) Synthetic requirement.\n§ 200.304 Bonds.\nUnrelated."
    assert extract_authority_section(text, "200.303") == "§ 200.303 Internal controls.\n(a) Synthetic requirement."
    assert extract_authority_section(text, "200.399") is None
    assert extract_authority_section(text, ".*") is None


def test_cfr_lookup_keeps_retrieved_evidence_if_heading_is_absent():
    backend = FakeBackend()
    backend.rows[0]["documentId"] = "s3://test-bucket/retrieval/dev/authority/part-200.md"
    backend.rows[0]["metadata"] = {"citation": "2 CFR Part 200"}
    backend.authority_section = lambda key, section: None
    result = chat({"question": "What does 2 CFR 200.999 say?", "mode": "evidence"}, backend)
    assert result["citations"][0]["label"] == "2 CFR Part 200"
    assert result["citations"][0]["excerpt"] == backend.rows[0]["content"]["text"]


def test_quote_typography_uses_original_source_text_without_accepting_word_changes():
    from chat_service.service import original_source_quote
    source = 'Controls should align with “Synthetic Framework” guidance.'
    assert original_source_quote(source, 'Controls should align with "Synthetic Framework" guidance.') == source
    assert original_source_quote(source, 'Controls must align with "Synthetic Framework" guidance.') is None
    assert original_source_quote(source, 'controls should align with "Synthetic Framework" guidance.') == source


def test_complete_source_sentence_over_300_characters_remains_a_valid_quote():
    backend = FakeBackend()
    original = 'The synthetic requirement is ' + 'documented controls ' * 16 + 'for this test.'
    assert 300 < len(original) < 600
    backend.rows[0]["content"]["text"] = original
    backend.output["evidence_quotes"] = {"S1": [original]}
    citation = chat({"question": "Test?"}, backend)["citations"][0]
    assert citation["quotes"] == [original]


def test_quote_matching_ignores_case_and_punctuation_but_displays_original():
    from chat_service.service import original_source_quote
    source = 'The Auditor reviews cases; records findings, and reports results.'
    assert original_source_quote(source, 'the auditor reviews cases records findings and reports results') == source


@pytest.mark.parametrize("changed", ["The auditor must comply", "The auditor may not comply", "The auditor must not fully comply"])
def test_quote_matching_preserves_wording_and_negations(changed):
    from chat_service.service import original_source_quote
    assert original_source_quote('The auditor must not comply.', changed) is None


@pytest.mark.parametrize("source,changed", [('The value is 1.5.', 'The value is 15'),
    ('The value is -5.', 'The value is 5'), ('The value is 1.5.', 'The value is 1,5')])
def test_quote_matching_preserves_numeric_values(source, changed):
    from chat_service.service import original_source_quote
    assert original_source_quote(source, changed) is None


def test_short_selected_fragment_expands_to_complete_original_sentence():
    from chat_service.service import original_source_quote
    source = 'First sentence. These controls should align with the guidance in “Synthetic Framework” or “Other Framework”. Next sentence.'
    assert original_source_quote(source, 'these controls should align with the guidance in') == 'These controls should align with the guidance in “Synthetic Framework” or “Other Framework”.'


def test_all_matching_quotations_are_preserved_without_count_or_character_caps():
    backend = FakeBackend()
    sentences = [f'Synthetic requirement {number} applies to every record.' for number in range(1, 6)]
    long_quote = 'Additional controls include ' + 'documented verification ' * 35 + 'for every record.'
    assert len(long_quote) > 600
    backend.rows[0]["content"]["text"] = '\n\n'.join(sentences + [long_quote])
    backend.output["evidence_quotes"] = {"S1": sentences + [long_quote]}
    response = chat({"question": "List all requirements"}, backend)
    assert response["citations"][0]["quotes"] == sentences + [long_quote]


def test_duplicate_matching_quotes_and_ids_are_deduplicated_without_rejecting_answer():
    backend = FakeBackend()
    backend.output["citation_ids"] = ["S1", "S1"]
    backend.output["evidence_quotes"] = {"S1": ["three synthetic items", "THREE SYNTHETIC ITEMS"]}
    citation = chat({"question": "How many?"}, backend)["citations"][0]
    assert citation["quotes"] == [backend.rows[0]["content"]["text"]]


def test_answer_character_count_is_not_an_independent_rejection_rule():
    backend = FakeBackend()
    backend.output["answer"] = 'Synthetic context. ' * 220 + '[S1]'
    assert len(backend.output["answer"]) > 3500
    assert chat({"question": "Test"}, backend)["answer"] == backend.output["answer"]


def test_generation_selects_all_supporting_passage_ids_and_returns_original_quotes():
    backend = FakeBackend()
    paragraphs = [f'Original requirement {i} applies.' for i in range(1, 6)]
    backend.rows[0]["content"]["text"] = '\n\n'.join(paragraphs)
    backend.output["evidence_quotes"] = {"S1": [f'P{i}' for i in range(1, 6)]}
    response = chat({"question": "All requirements?"}, backend)
    assert response["citations"][0]["quotes"] == paragraphs
    supplied = json.loads(backend.inputs[1])
    assert supplied[0]["passages"]["P5"] == paragraphs[4]
    assert "excerpt" not in supplied[0]  # no duplicate copy in the generation context


def test_invented_passage_ids_cannot_be_returned_as_evidence():
    backend = FakeBackend()
    backend.output["evidence_quotes"] = {"S1": ["P999"]}
    with pytest.raises(ChatError):
        chat({"question": "Test?"}, backend)


def test_warning_returns_answer_and_citations_and_grounding_uses_original_plain_text():
    backend = FakeBackend()
    seen = []
    warning = {"code": "LOW_RELEVANCE", "message": "Review the cited passages."}
    def check(question, evidence, answer):
        seen.append(evidence)
        return warning
    backend.check_output = check
    response = chat({"question": "How many?"}, backend)
    assert response["generated"] and response["citations"]
    assert response["warnings"] == [warning]
    assert backend.rows[0]["content"]["text"] in seen[0]
    assert "Synthetic unresolved discrepancy" in seen[0]
    assert '"passages"' not in seen[0] and 's3://' not in seen[0]


def test_grounding_block_returns_retrieved_evidence_without_rejected_answer():
    backend = FakeBackend()

    def blocked(*args):
        raise ChatError(422, "OUTPUT_GROUNDING_BLOCKED", "Blocked")

    backend.check_output = blocked
    result = chat({"question": "How many test items?"}, backend)
    assert result["status"] == "retrieval_only"
    assert result["generated"] is False
    assert backend.output["answer"] not in result["answer"]
    assert backend.rows[0]["content"]["text"] in result["answer"]
    assert result["citations"][0]["excerpt"] == backend.rows[0]["content"]["text"]


def test_partial_answer_returns_only_verified_relevant_material():
    backend = FakeBackend()
    backend.rows.append({**backend.rows[0],
                         "documentId": "s3://test-bucket/retrieval/dev/manual/OTHER.md"})
    backend.output.update(answer="The checklist has three items [S1]. The retrieved text does not list them.",
                          status="insufficient_evidence")
    result = chat({"question": "List the test checklist items."}, backend)
    assert result["status"] == "insufficient_evidence"
    assert result["answer"] == backend.checked
    assert [source["id"] for source in result["citations"]] == ["S1"]


def test_collects_complete_numbered_authority_without_model_rewriting():
    backend = FakeBackend()
    backend.rows[0].update(documentId="s3://test-bucket/retrieval/dev/authority/TEST.md",
                           metadata={"citation": "2 CFR Part 200"})
    text = "§ 200.303 Synthetic section.\nThe recipient must:\n(a) Establish controls.\n(b) Test controls."
    backend.authority_section = lambda key, section: text
    result = chat({"question": "List all two requirements in 2 CFR 200.303, including paragraph (b)."}, backend)
    assert result["status"] == "answered"
    assert not backend.generated
    assert "(a) Establish controls.\n(b) Test controls." in result["answer"]
    assert result["citations"][0]["quotes"] == [text]
    backend.output.update(answer="No further text.", status="insufficient_evidence",
                          citation_ids=[], evidence_quotes={})
    chat({"question": "List all three requirements in 2 CFR 200.303, including paragraph (c)."}, backend)
    assert backend.generated


def test_conflict_grounding_block_keeps_only_original_supporting_passages():
    backend = FakeBackend()
    backend.rows.append({
        "documentId": "s3://test-bucket/retrieval/dev/manual/OTHER.md",
        "content": {"text": "The other checklist has four items."},
    })
    backend.output.update(
        answer="The copies give different counts. [S1][S2]",
        citation_ids=["S1", "S2"], evidence_quotes={"S1": ["P1"], "S2": ["P1"]},
        status="conflicting_sources",
    )

    def blocked(*args):
        raise ChatError(422, "OUTPUT_GROUNDING_BLOCKED", "Blocked")

    backend.check_output = blocked
    result = chat({"question": "What is the checklist count?"}, backend)
    assert result["status"] == "conflicting_sources"
    assert result["generated"] is False
    assert backend.output["answer"] not in result["answer"]
    assert [source["quotes"] for source in result["citations"]] == [
        [row["content"]["text"]] for row in backend.rows
    ]
