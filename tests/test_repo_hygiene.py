"""Ensure agency content and .docx drafts stay out of Git."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_gitignore_blocks_agency_content():
    rules = (ROOT / ".gitignore").read_text().splitlines()
    assert "content/" in rules
    assert "*.docx" in rules
    assert "!tests/fixtures/**/*.docx" in rules


def test_no_tracked_docx_outside_fixtures():
    tracked = subprocess.run(
        ["git", "ls-files", "*.docx"], capture_output=True, text=True, cwd=ROOT
    ).stdout.split()
    assert all(p.startswith("tests/fixtures/") for p in tracked)
