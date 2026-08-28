"""Plain-Language Policy Diff — Streamlit app.

Upload two versions of a policy document, pick a role (tenant or
landlord), and get a ranked, plain-language explanation of what
changed and how it affects that role. Single-process Streamlit app:
no HTTP server, no session IDs, no database — everything lives in
st.session_state for the duration of the browser session.
"""

import streamlit as st

from src.models import Change
from src.extraction import extract_text
from src.diffing import structural_diff
from src.llm import rank_and_explain

st.set_page_config(page_title="Plain-Language Policy Diff", layout="centered")

st.title("Plain-Language Policy Diff")
st.write(
    "Upload an older and a newer version of a policy document and get a "
    "ranked, plain-English breakdown of what changed and how it affects you."
)

if "role" not in st.session_state:
    st.session_state.role = None
if "changes" not in st.session_state:
    st.session_state.changes = None
if "no_changes" not in st.session_state:
    st.session_state.no_changes = False

st.subheader("1. Who are you?")
role_choice = st.radio(
    "I'm a...",
    options=["tenant", "landlord"],
    index=None,
    format_func=lambda r: r.capitalize(),
    key="role_radio",
)
st.session_state.role = role_choice

st.subheader("2. Upload the two document versions")
col1, col2 = st.columns(2)
with col1:
    file_v1 = st.file_uploader(
        "Older version", type=["pdf", "txt"], key="file_v1"
    )
with col2:
    file_v2 = st.file_uploader(
        "Newer version", type=["pdf", "txt"], key="file_v2"
    )

st.subheader("3. Compare")

missing = []
if not st.session_state.role:
    missing.append("a role (tenant or landlord)")
if not file_v1:
    missing.append("the older document version")
if not file_v2:
    missing.append("the newer document version")

compare_clicked = st.button("Compare Documents", disabled=bool(missing))

if missing:
    st.info("Please provide: " + ", ".join(missing) + ".")

if compare_clicked and not missing:
    st.session_state.changes = None
    st.session_state.no_changes = False
    try:
        with st.spinner("Reading documents..."):
            old_text = extract_text(file_v1)
            new_text = extract_text(file_v2)

        with st.spinner("Comparing versions..."):
            chunks = structural_diff(old_text, new_text)

        if not chunks:
            st.session_state.no_changes = True
        else:
            with st.spinner("Explaining changes..."):
                changes = rank_and_explain(chunks, st.session_state.role)
            st.session_state.changes = changes
    except ValueError as e:
        st.error(str(e))
    except RuntimeError as e:
        st.error(str(e))

if st.session_state.no_changes:
    st.success("No changes detected between these two documents.")

if st.session_state.changes:
    st.subheader("Results")
    changes: list[Change] = st.session_state.changes
    top_ids = {c.id for c in changes[:3]}

    rank_colors = {
        5: "#d32f2f",
        4: "#f57c00",
        3: "#fbc02d",
        2: "#689f38",
        1: "#9e9e9e",
    }

    for change in changes:
        is_top = change.id in top_ids
        rank_color = rank_colors.get(change.rank, "#9e9e9e")

        with st.container(border=True):
            if is_top:
                st.markdown("**Top change**")
            st.markdown(f"### {change.plain_language}")

            badge_col1, badge_col2 = st.columns([1, 3])
            with badge_col1:
                st.markdown(
                    f"<span style='background-color:{rank_color};"
                    f"color:white;padding:2px 10px;border-radius:12px;"
                    f"font-weight:bold;'>Rank {change.rank}/5</span>",
                    unsafe_allow_html=True,
                )
            with badge_col2:
                st.markdown(f"Affects: **{change.affected_role.capitalize()}**")

            with st.expander("Show original text"):
                st.text(change.original_text)
