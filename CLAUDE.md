# Plain-Language Policy Diff

## What this is
Tenant/landlord policy document diff tool. User uploads two versions
of a document, selects their role (tenant or landlord), and gets a
ranked, plain-language explanation of what changed and how it affects them.

Plain-Language Policy Diff - Azmain
Problem: Terms of service, benefit rules, and bill amendments change constantly,
and the change is buried in legal language.

Build: Upload two versions of a document, produce a diff written for a
non-lawyer, and rank changes by who they actually affect.

Demo: Diff two real versions of a well-known policy and read the top
three changes aloud.

## Stack
- Single Streamlit app — no separate backend/frontend processes, no HTTP
  API, no tunnel. `app.py` is both the UI and the server.
- LLM: Google Gemini API (free tier, via Google AI Studio) using the
  official `google-genai` Python SDK — not Vertex AI, no GCP
  project/billing required. Tries a fallback chain of model ids
  (`MODEL_CANDIDATES` in `src/llm.py`, currently headed by
  `gemini-3.6-flash`) rather than hardcoding one, so a retired model id
  or a transient overload (503) doesn't break the whole demo
- Diffing: custom paragraph-level structural diff in Python (`src/diffing.py`),
  then Gemini for plain-language rewrite + impact ranking per changed chunk
- Text extraction: `pypdf` for PDF, plain `.txt` supported; DOCX out of scope for MVP
- State: Streamlit `st.session_state` only — no database. Everything lives
  for the duration of the browser session; nothing needs to persist across restarts.
- Dependencies: `requirements.txt` (pip), no CMake/no C++ toolchain

## Structure
```
policy-diff/
├── requirements.txt
├── app.py                        # Streamlit UI: role selector, uploaders, results
├── src/
│   ├── __init__.py
│   ├── models.py                  # dataclasses: DiffChunk, Change
│   ├── extraction.py              # extract_text(uploaded_file) -> str, dispatch by extension
│   ├── diffing.py                 # structural_diff(old_text, new_text) -> list[DiffChunk]
│   └── llm.py                     # Gemini client: rank_and_explain(chunks, role) -> list[Change]
└── .streamlit/
    └── secrets.toml.example       # placeholder: GEMINI_API_KEY = "AIza..."
```

## Module contract
This is the fixed interface between `app.py` and `src/`. Both sides
build against this without needing to coordinate further — do not
change function names or shapes without updating this section first.

`src/models.py`
```python
@dataclass
class DiffChunk:
    original_text: str      # verbatim excerpt from the newer document
    kind: str                # "added" | "removed" | "changed"

@dataclass
class Change:
    id: int
    original_text: str       # verbatim excerpt
    plain_language: str      # one or two sentence plain-English explanation
    affected_role: str        # "tenant" | "landlord"
    rank: int                  # 1-5, 5 = most impactful
```

`src/extraction.py`
```python
def extract_text(uploaded_file) -> str:
    """uploaded_file is a Streamlit UploadedFile (has .name, .read()).
    Dispatches on file extension (.pdf -> pypdf, .txt -> decode).
    Raises ValueError with a human-readable message on unsupported type
    or extraction failure."""
```

`src/diffing.py`
```python
def structural_diff(old_text: str, new_text: str) -> list[DiffChunk]:
    """Paragraph-level structural diff (difflib-style). Returns only the
    chunks that changed between old_text and new_text."""
```

`src/llm.py`
```python
def rank_and_explain(chunks: list[DiffChunk], role: str) -> list[Change]:
    """role is "tenant" or "landlord" — passed into the Gemini prompt to
    frame "who is affected". Returns Change objects sorted by rank
    descending (5 = most impactful, 1 = least). Reads the API key from
    st.secrets["GEMINI_API_KEY"]. Raises RuntimeError with a
    human-readable message on API failure."""
```

`app.py` orchestrates: role radio → two file uploaders → on submit,
call `extraction.extract_text` on both files → `diffing.structural_diff`
→ `llm.rank_and_explain` → render the returned `Change` list (already
sorted by rank descending), with the top 3 visually prominent for the
"read the top three aloud" demo. Show a loading spinner during the
diff+LLM step. Catch and display `ValueError`/`RuntimeError` from
`src/` as a user-facing `st.error`, never an uncaught traceback.

## API key setup
- Get a free key from Google AI Studio (aistudio.google.com/apikey) —
  no GCP project or billing account required for the free tier.
- **Local dev**: put the key in `.streamlit/secrets.toml` (gitignored,
  never committed) as `GEMINI_API_KEY = "AIza..."`. Streamlit loads
  this automatically; access it in code via `st.secrets["GEMINI_API_KEY"]`.
  Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and
  fill in the real key to get started.
- **Public deploy (Streamlit Community Cloud)**: the key is re-entered
  in the Streamlit Cloud dashboard's "Secrets" panel for the deployed
  app — it is never read from a file that gets pushed to GitHub. So the
  key is set up twice: once locally in `.streamlit/secrets.toml`, once
  in the dashboard at deploy time.
- `src/llm.py` should fail with a clear `st.error` message (not a raw
  exception) if `GEMINI_API_KEY` is missing from `st.secrets` when
  the diff is run — don't let it silently send unauthenticated requests.
- Free tier is rate-limited (requests/minute and requests/day) — one
  batched call per diff (not one per chunk) keeps a live demo well
  within quota.

## Conventions
- Role selection (tenant/landlord) happens before upload; it's passed
  into every Gemini prompt to frame "who is affected"
- Each detected change gets: plain-language summary, affected-role tag,
  severity rank (1-5)
- No HTTP, no CORS, no session IDs — everything is in-process function
  calls within a single Streamlit run

## Not doing
- No Vertex AI, no GCP project/billing — Gemini API free tier via
  Google AI Studio only
- No user accounts/auth — single-session demo tool
- No database — `st.session_state` holds results for the active session
- No DOCX support

## Running the demo
- Local: `streamlit run app.py` (opens on http://localhost:8501)
- Public: push to GitHub → connect the repo on share.streamlit.io →
  add `GEMINI_API_KEY` in the app's Secrets panel → deploy. No
  tunnel, no separate hosting for frontend vs backend.
