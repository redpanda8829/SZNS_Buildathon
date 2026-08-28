"""Data models shared across the extraction, diffing, and LLM modules.

These dataclasses are the fixed contract between src/ and app.py — do not
rename fields or change shapes without updating the module contract.
"""

from dataclasses import dataclass


@dataclass
class DiffChunk:
    """A single paragraph-level change between two document versions."""

    original_text: str  # verbatim excerpt from the newer document (or the
    # old document, for a pure removal — see structural_diff docstring)
    kind: str  # "added" | "removed" | "changed"


@dataclass
class Change:
    """A ranked, plain-language explanation of one DiffChunk."""

    id: int  # sequential, starting at 1
    original_text: str  # verbatim excerpt
    plain_language: str  # one or two sentence plain-English explanation
    affected_role: str  # "tenant" | "landlord"
    rank: int  # 1-5, 5 = most impactful
