"""Shared data types for the standardization pipeline."""

from dataclasses import dataclass
from typing import Literal

BlockKind = Literal["heading", "paragraph", "list_item", "table", "image"]
GapKind = Literal[
    "missing_required",
    "placeholder",
    "struck_text",
    "citation_issue",
    "contradiction",
    "needs_alt_text",
    "needs_agency_review",
    "edited_text",
    "unmapped_source",
]


@dataclass
class Block:
    """One numbered piece of a source draft, in document order."""

    id: str
    doc_id: str
    kind: BlockKind
    level: int
    text: str
    struck: bool = False
    has_alt_text: bool | None = None


@dataclass
class Gap:
    """One item for the gap report sent to the agency."""

    doc_id: str
    location: str
    kind: GapKind
    detail: str
