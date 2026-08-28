"""Paragraph-level structural diff between two document versions.

Uses Python's stdlib difflib.SequenceMatcher on paragraphs — "custom" here
means no external diff library and no LLM call in this module, not a
hand-rolled Myers diff.
"""

import difflib
import re

from .models import DiffChunk


def _split_paragraphs(text: str) -> list[str]:
    """Split text into paragraphs on blank-line boundaries, dropping any
    paragraphs that are empty after stripping."""
    if not text:
        return []
    raw_paragraphs = re.split(r"\n\s*\n+", text.strip())
    return [p.strip() for p in raw_paragraphs if p.strip()]


def structural_diff(old_text: str, new_text: str) -> list[DiffChunk]:
    """Diff two document versions paragraph-by-paragraph.

    Returns only paragraphs that changed (identical paragraphs are omitted).
    A paragraph present in both but reworded emits ONE DiffChunk with
    kind="changed" whose original_text is the NEW version's text. A
    paragraph only in old_text emits kind="removed" (original_text = old
    paragraph). A paragraph only in new_text emits kind="added"
    (original_text = new paragraph). Chunks are returned in document order
    (the order difflib's opcodes walk both sequences in lockstep, so
    removals land at their approximate original position relative to
    surrounding adds/changes).
    """
    old_paragraphs = _split_paragraphs(old_text)
    new_paragraphs = _split_paragraphs(new_text)

    matcher = difflib.SequenceMatcher(None, old_paragraphs, new_paragraphs, autojunk=False)

    chunks: list[DiffChunk] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        elif tag == "delete":
            for k in range(i1, i2):
                chunks.append(DiffChunk(original_text=old_paragraphs[k], kind="removed"))
        elif tag == "insert":
            for k in range(j1, j2):
                chunks.append(DiffChunk(original_text=new_paragraphs[k], kind="added"))
        elif tag == "replace":
            old_slice = old_paragraphs[i1:i2]
            new_slice = new_paragraphs[j1:j2]
            n_pairs = min(len(old_slice), len(new_slice))
            # Pair up paragraphs index-wise as "changed"; anything left
            # over on either side is a genuine removal/addition.
            for k in range(n_pairs):
                chunks.append(DiffChunk(original_text=new_slice[k], kind="changed"))
            for extra in old_slice[n_pairs:]:
                chunks.append(DiffChunk(original_text=extra, kind="removed"))
            for extra in new_slice[n_pairs:]:
                chunks.append(DiffChunk(original_text=extra, kind="added"))

    return chunks
