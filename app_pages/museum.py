"""Live keyless CC0 museum & Getty Vocabularies cross-check page."""

from __future__ import annotations

import streamlit as st

from artscope.graph.provenance import screen_provenance_text
from ui.data import load_getty_records, load_museum_records
from ui.theme import hero, inject_style

try:
    from PIL import Image  # noqa: F401
    _PIL_AVAILABLE = True
except ImportError:
    _PIL_AVAILABLE = False

inject_style()
hero(
    "Museum & authority lookup",
    "Verify artists, mediums, and museum provenance records live.",
    "Cross-check any artist or medium across three free, keyless open-access endpoints: "
    "Art Institute of Chicago (CC0), The Met Collection API v1.1 (CC0), and Getty Vocabularies ULAN/AAT (ODC-By 1.0).",
    "No price claims are derived from museum metadata; provenance narratives always require human review.",
)

with st.container(border=True):
    c1, c2, c3, c4 = st.columns([2.2, 1, 0.9, 1])
    with c1:
        query = st.text_input("Artist or medium term", placeholder="e.g., Rembrandt, Hilma af Klint, oil paint")
    with c2:
        vocab = st.selectbox("Getty vocabulary", ["ulan", "aat"])
    with c3:
        limit = st.number_input("Max per source", min_value=1, max_value=10, value=5, step=1)
    with c4:
        offline = st.toggle("Offline mode", value=False)
    search_clicked = st.button("Search live open records", type="primary", icon=":material/search:")

if not query.strip():
    st.info("Enter an artist name or medium above to query The Met, Art Institute of Chicago, and Getty Vocabularies.", icon=":material/info:")
    st.stop()

if not search_clicked and "museum_last_query" not in st.session_state:
    st.stop()

if search_clicked:
    st.session_state["museum_last_query"] = (query.strip(), vocab, int(limit), bool(offline))

term, selected_vocab, max_items, is_offline = st.session_state["museum_last_query"]

getty_res = load_getty_records(term, vocab=selected_vocab, limit=max_items, offline=is_offline)
museum_res = load_museum_records(term, limit=max_items, offline=is_offline)

counts = museum_res.get("counts") or {}
with st.container(horizontal=True):
    st.metric(f"Getty {selected_vocab.upper()}", len(getty_res.get("records") or []), border=True)
    st.metric("Art Institute of Chicago", counts.get("artic", 0), border=True)
    st.metric("The Met Open Access", counts.get("met", 0), border=True)

st.subheader(f"Getty Vocabularies ({selected_vocab.upper()})", anchor=False, icon=":material/menu_book:")
getty_records = getty_res.get("records") or []
if not getty_records:
    for gap in getty_res.get("gaps") or ["No Getty records returned."]:
        st.caption(f"- {gap}")
else:
    for rec in getty_records:
        with st.container(border=True):
            st.markdown(f"**{rec['label']}** (`{rec['id']}`)")
            if rec.get("biography"):
                st.write(rec["biography"])
            if rec.get("scope_note"):
                st.write(rec["scope_note"])
            st.caption(f"{rec['license']} · retrieved {rec['retrieved_at']}")
            if str(rec.get("source_url") or "").startswith(("http://", "https://")):
                st.link_button("Open Getty record", rec["source_url"], icon=":material/open_in_new:")

st.subheader("Museum collection records (CC0)", anchor=False, icon=":material/museum:")
museum_records = museum_res.get("records") or []
if not museum_records:
    for gap in museum_res.get("gaps") or ["No museum records returned."]:
        st.caption(f"- {gap}")
else:
    for rec in museum_records:
        with st.expander(f"{rec['source']} — {rec['title']} ({rec.get('date_display') or 'date unrecorded'})"):
            img_col, body_col = st.columns([1, 2])
            with img_col:
                img = str(rec.get("image_url") or "")
                if img.startswith(("http://", "https://")) and _PIL_AVAILABLE:
                    st.image(img)
                else:
                    st.caption("No public image URL previewed.")
            with body_col:
                st.markdown(f"**Artist:** {rec.get('artist_display') or 'Unrecorded'}")
                st.markdown(f"**Medium:** {rec.get('medium') or 'Unrecorded'}")
                if rec.get("credit_line"):
                    st.caption(f"Credit: {rec['credit_line']}")
                if rec.get("provenance_text"):
                    st.warning(
                        "Unstructured museum custody narrative (requires human review, never clean title): "
                        + rec["provenance_text"][:600],
                        icon=":material/history_edu:",
                    )
                    screened = screen_provenance_text(rec["provenance_text"])
                    for flag in screened["flags"]:
                        st.error(f"Screening cue: {flag}", icon=":material/flag:")
                    for cue in screened["keyword_cues"]:
                        st.caption(f"Cue: {cue}")
                if rec.get("exhibition_history"):
                    st.markdown("**Exhibition history (excerpt):** " + rec["exhibition_history"][:500])
                if rec.get("getty_ulan_urls"):
                    st.caption("Getty ULAN: " + ", ".join(rec["getty_ulan_urls"]))
                st.caption(f"{rec['license']} · retrieved {rec['retrieved_at']}")
                if str(rec.get("source_url") or "").startswith(("http://", "https://")):
                    st.link_button("Open museum record", rec["source_url"], icon=":material/open_in_new:")

all_gaps = [*(getty_res.get("gaps") or []), *(museum_res.get("gaps") or [])]
if all_gaps:
    with st.expander("Named coverage gaps", icon=":material/info:"):
        for gap in all_gaps:
            st.markdown(f"- {gap}")
