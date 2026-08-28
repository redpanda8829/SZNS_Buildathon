"""Plain-Language Policy Diff — core logic package.

Re-exports the public contract so app.py can do:
    from src import DiffChunk, Change, extract_text, structural_diff, rank_and_explain
"""

from .diffing import structural_diff
from .extraction import extract_text
from .llm import rank_and_explain
from .models import Change, DiffChunk

__all__ = [
    "DiffChunk",
    "Change",
    "extract_text",
    "structural_diff",
    "rank_and_explain",
]
