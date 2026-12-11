"""Tests for scripts/upload_retrieval.py: bucket check and the --replace update plan."""

import importlib.util
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("upload_retrieval", Path(__file__).resolve().parents[1] / "scripts" / "upload_retrieval.py")
upload_retrieval = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(upload_retrieval)

PREFIX = "retrieval/dev/"


def objs(*keys):
    return [{"Key": k} for k in keys]


def test_bucket_name_comes_from_account():
    assert upload_retrieval.expected_bucket("123456789012") == "pi-assistant-content-123456789012"


def test_first_upload_needs_empty_prefix():
    with pytest.raises(ValueError, match="--replace"):
        upload_retrieval.stale_keys(objs(PREFIX + "manual/a.md"), PREFIX, {PREFIX + "manual/a.md"}, replace=False)


def test_first_upload_into_empty_prefix_deletes_nothing():
    assert upload_retrieval.stale_keys(objs("content/x.docx"), PREFIX, {PREFIX + "manual/a.md"}, replace=False) == []


def test_replace_deletes_only_prefix_objects_missing_from_package():
    before = objs(PREFIX + "manual/a.md", PREFIX + "manual/old.md", "content/out/PE.docx")
    stale = upload_retrieval.stale_keys(before, PREFIX, {PREFIX + "manual/a.md", PREFIX + "manual/new.md"}, replace=True)
    assert stale == [PREFIX + "manual/old.md"]
