"""Tests for the extract stage (convert.py): block order, strike handling, hyperlinks, images."""

import pytest

from pi_standardize.convert import extract_blocks, read_blocks, write_blocks
from tests.fixtures.make_fixtures import make_fixture_docx, make_partial_strike_docx


@pytest.fixture
def fixture(tmp_path):
    return make_fixture_docx(tmp_path)


def test_ids_follow_document_order(fixture):
    blocks = extract_blocks(fixture, "TST")
    assert [b.id for b in blocks][:3] == ["TST-0001", "TST-0002", "TST-0003"]


def test_heading_levels(fixture):
    hs = [b for b in extract_blocks(fixture, "TST") if b.kind == "heading"]
    assert [h.level for h in hs] == [1, 2]


def test_strikethrough_is_marked(fixture):
    struck = [b for b in extract_blocks(fixture, "TST") if b.struck]
    assert len(struck) == 1
    assert struck[0].text == "This sentence was deleted by the author."


def test_partial_strike_splits_block(tmp_path):
    blocks = extract_blocks(make_partial_strike_docx(tmp_path), "TST")
    assert [(b.text, b.struck) for b in blocks] == [
        ("Keep this part.", False),
        ("Remove this part.", True),
    ]


def test_typed_list_numbers_are_stripped(fixture):
    items = [b.text for b in extract_blocks(fixture, "TST") if b.kind == "list_item"]
    assert items == ["Call the primary number.", "Record the result.", "Leave a voicemail."]


def test_table_text(fixture):
    tables = [b for b in extract_blocks(fixture, "TST") if b.kind == "table"]
    assert tables[0].text == "Status | Count\nEligible | 2"


def test_image_without_alt_text_flagged(fixture):
    imgs = [b for b in extract_blocks(fixture, "TST") if b.kind == "image"]
    assert imgs[0].has_alt_text is False


def test_roundtrip_jsonl(fixture, tmp_path):
    blocks = extract_blocks(fixture, "TST")
    write_blocks(blocks, tmp_path / "b.jsonl")
    assert read_blocks(tmp_path / "b.jsonl") == blocks


def test_hyperlink_text_is_kept(tmp_path):
    from tests.fixtures.make_fixtures import make_hyperlink_docx

    blocks = extract_blocks(make_hyperlink_docx(tmp_path), "TST")
    assert blocks[0].text == "See POMS DI 23030.001 for details."


def test_double_strike_and_table_strike(tmp_path):
    from tests.fixtures.make_fixtures import make_strike_variants_docx

    blocks = extract_blocks(make_strike_variants_docx(tmp_path), "TST")
    assert [(b.kind, b.text, b.struck) for b in blocks] == [
        ("paragraph", "Double struck text.", True),
        ("table", "Kept cell text.", False),
        ("table", "Struck cell text.", True),
    ]


def test_accessibility_check_sees_strike_in_table(tmp_path):
    from pi_standardize.render_docx import check_accessibility
    from tests.fixtures.make_fixtures import make_strike_variants_docx

    assert "strikethrough text" in check_accessibility(make_strike_variants_docx(tmp_path))
