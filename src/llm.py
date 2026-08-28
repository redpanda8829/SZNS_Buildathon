"""Gemini-powered plain-language rewrite + impact ranking of diff chunks."""

import json
import time

from google import genai
from google.genai import errors as gerrors
from google.genai import types as gtypes
import streamlit as st

from .models import Change, DiffChunk

VALID_ROLES = {"tenant", "landlord"}

# Tried in order. If one is retired (404) or persistently overloaded
# (503 after a retry), fall through to the next rather than failing the
# whole request — Gemini model ids get deprecated/renamed periodically,
# and free-tier models occasionally see demand spikes.
MODEL_CANDIDATES = [
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-2.5-flash",
    "gemini-2.0-flash",
]

_SYSTEM_PROMPT = """You are a plain-language policy analyst. You help \
non-lawyers understand what changed between two versions of a policy \
document (e.g. a lease, terms of service, or benefit rules) and how each \
change actually affects them.

For each numbered chunk you are given, you must:
1. Write a 1-2 sentence plain-language explanation of what changed and why \
it matters, written for a non-lawyer.
2. Decide which party is most affected by this specific change: "tenant" \
or "landlord". This is usually — but not always — the same as the \
perspective you were asked to write for; pick whichever party the change \
actually falls on.
3. Assign an impact severity rank from 1 to 5 (5 = most impactful, 1 = \
least impactful), judged from the perspective of the requested role — \
how much this change matters to THAT person, not to the other party.

You must respond with ONLY a strict JSON array, one object per input \
chunk, in the exact same order as the input chunks. No prose before or \
after the array, no markdown code fences. Each object must have exactly \
these keys:
  "plain_language": string
  "affected_role": "tenant" or "landlord"
  "rank": integer from 1 to 5
"""


def _build_prompt(chunks: list[DiffChunk], role: str) -> str:
    chunk_blocks = []
    for i, chunk in enumerate(chunks, start=1):
        chunk_blocks.append(
            f"Chunk {i} (change type: {chunk.kind}):\n{chunk.original_text}"
        )
    chunks_text = "\n\n".join(chunk_blocks)

    return (
        f"The user reviewing this diff is a {role}.\n\n"
        f"Here are {len(chunks)} changed passages from a policy document, "
        "in document order. For each one, provide a plain-language "
        "explanation, the most-affected role, and an impact rank (1-5) "
        f"from the {role}'s perspective.\n\n"
        f"{chunks_text}\n\n"
        f"Respond with a JSON array of exactly {len(chunks)} objects, in "
        "the same order as the chunks above. Respond with ONLY the JSON "
        "array — no other text."
    )


def _get_api_key():
    try:
        api_key = st.secrets["GEMINI_API_KEY"]
    except Exception as e:
        raise RuntimeError(
            "GEMINI_API_KEY not found in .streamlit/secrets.toml — "
            "see .streamlit/secrets.toml.example"
        ) from e

    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY not found in .streamlit/secrets.toml — "
            "see .streamlit/secrets.toml.example"
        )

    return api_key


def _parse_response(text: str, expected_len: int) -> list[dict]:
    text = text.strip()

    # Strip markdown code fences if Gemini wrapped the JSON despite
    # instructions not to.
    if text.startswith("```"):
        lines = text.split("\n")
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("[")
        end = text.rfind("]")
        if start == -1 or end == -1 or end < start:
            raise RuntimeError(
                "Could not parse Gemini's response as JSON (no JSON array "
                f"found). Raw response: {text[:500]!r}"
            )
        snippet = text[start : end + 1]
        try:
            data = json.loads(snippet)
        except json.JSONDecodeError as e:
            raise RuntimeError(
                f"Could not parse Gemini's response as JSON: {e}. "
                f"Raw response: {text[:500]!r}"
            ) from e

    if not isinstance(data, list):
        raise RuntimeError(
            f"Expected a JSON array from Gemini, got {type(data).__name__}. "
            f"Raw response: {text[:500]!r}"
        )

    if len(data) != expected_len:
        raise RuntimeError(
            f"Expected {expected_len} items in Gemini's JSON response, "
            f"got {len(data)}."
        )

    for i, item in enumerate(data):
        if not isinstance(item, dict):
            raise RuntimeError(
                f"Expected item {i} in Gemini's JSON response to be an "
                f"object, got {type(item).__name__}."
            )

    return data


def _generate_with_fallback(client: "genai.Client", prompt: str):
    """Try each model in MODEL_CANDIDATES in order.

    - Auth failures (401/403) abort immediately — every model would fail
      the same way, so there's no point burning through the list.
    - A 503 (overloaded) gets one short retry on the same model, since
      that's usually a transient demand spike; if it's still down, or if
      the model 404s (retired) or hits a 429, move to the next candidate.
    - If every candidate fails, raise RuntimeError summarizing the last
      error and which models were tried.
    """
    last_error: Exception | None = None

    for model_name in MODEL_CANDIDATES:
        for attempt in range(2):
            try:
                return client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=gtypes.GenerateContentConfig(
                        system_instruction=_SYSTEM_PROMPT,
                        response_mime_type="application/json",
                    ),
                )
            except gerrors.ClientError as e:
                if e.code in (401, 403):
                    raise RuntimeError(
                        f"Gemini API authentication failed: {e}"
                    ) from e
                last_error = e
                break  # 404/429/etc: no point retrying this model
            except gerrors.ServerError as e:
                last_error = e
                if attempt == 0:
                    time.sleep(1.5)
                    continue  # one retry on the same model
                break  # still down after retry: try the next model
            except gerrors.APIError as e:
                last_error = e
                break
            except Exception as e:
                last_error = e
                break

    tried = ", ".join(MODEL_CANDIDATES)
    raise RuntimeError(
        f"Gemini API request failed on every available model ({tried}). "
        f"Last error: {last_error}"
    ) from last_error


def rank_and_explain(chunks: list[DiffChunk], role: str) -> list[Change]:
    """Send all chunks to Gemini in one call for plain-language rewrite,
    affected-role tagging, and impact ranking.

    Raises:
        ValueError: if role is not "tenant" or "landlord".
        RuntimeError: if the API key is missing, the Gemini API call
            fails, or Gemini's response can't be parsed into the expected
            shape.
    """
    if role not in VALID_ROLES:
        raise ValueError(f"role must be 'tenant' or 'landlord', got {role!r}")

    if not chunks:
        return []

    api_key = _get_api_key()

    client = genai.Client(api_key=api_key)

    prompt = _build_prompt(chunks, role)

    response = _generate_with_fallback(client, prompt)

    try:
        response_text = response.text
    except Exception as e:
        raise RuntimeError(
            f"Gemini returned no usable text response: {e}"
        ) from e

    if not response_text:
        raise RuntimeError("Gemini returned an empty response.")

    parsed = _parse_response(response_text, len(chunks))

    changes: list[Change] = []
    for idx, (chunk, item) in enumerate(zip(chunks, parsed), start=1):
        affected_role = item.get("affected_role")
        if affected_role not in VALID_ROLES:
            affected_role = role

        try:
            rank = int(item.get("rank"))
        except (TypeError, ValueError):
            rank = 3
        rank = max(1, min(5, rank))

        changes.append(
            Change(
                id=idx,
                original_text=chunk.original_text,
                plain_language=str(item.get("plain_language", "")).strip(),
                affected_role=affected_role,
                rank=rank,
            )
        )

    changes.sort(key=lambda c: (-c.rank, c.id))
    return changes
