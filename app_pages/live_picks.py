"""Live ROI-ranked opportunities with on-site purchase and evidence guidance."""

from __future__ import annotations

from typing import Any

import pandas as pd

import streamlit as st

from artscope.config import load_config
from artscope.db import Database
from artscope.ledger import record_feed
from ui.data import load_ledger_observations, load_live_buy_now
from ui.format import (
    benchmark_frame,
    confidence_badge,
    evidence_rows,
    human_time,
    live_listing_chart_spec,
    live_listing_frame,
    live_source_frame,
    purchase_frame,
    roi_breakdown_frame,
    roi_gap_label,
    score_breakdown_frame,
    short_text,
    signal_badge,
    source_link,
    text,
    usd,
)
from ui.theme import hero, inject_style

ART_TYPES = ("Painting", "Sculpture", "Photograph", "Print", "Work on Paper", "Mixed Media")


# PIL may fail to load _imaging DLL on some environments
try:
    from PIL import Image
    _PIL_AVAILABLE = True
except ImportError:
    _PIL_AVAILABLE = False


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _roi(item: Any) -> dict[str, Any]:
    return _dict(item.get("roi_signal"))


def _score(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


inject_style()
hero(
    "Live ROI picks",
    "Every score, source, and purchase step in one place.",
    "This page shows the full live evidence behind each opportunity: asking price, comparable benchmark, "
    "ROI math, listing-quality math, source trail, and exactly how to verify and buy through the seller.",
    "Live public sources only. No synthetic seed lots or bundled snapshots. Research and education only - not financial advice.",
)

with st.container(border=True):
    st.markdown("**How ranking works (visible math)**")
    st.markdown(
        "- **ROI signal (0-100):** comparable evidence 0-40 + benchmark gap 0-30 + listing quality 0-20 + freshness/transparency 0-10.\n"
        "- **Comparable benchmark:** same artist and same medium from live auction lots. Visible realized prices with buyer's premium are preferred; estimate midpoints are fallback.\n"
        "- **Value score (0-100):** live Wikidata authority 0-35 + catalogue detail 0-25 + price accessibility 0-25 + listing transparency 0-15.\n"
        "- **Purchase:** open the seller listing, confirm live price/availability, request condition/provenance/title docs, then use the seller checkout."
    )

with st.container(border=True):
    st.markdown("**Choose what to check**")
    type_col, price_col, limit_col, rank_col = st.columns([2, 1, 1, 1.3])
    with type_col:
        art_types = st.multiselect("Art types", ART_TYPES, default=list(ART_TYPES))
    with price_col:
        max_price = st.number_input("Max ask (USD, 0 = any)", min_value=0, value=0, step=1000)
    with limit_col:
        limit = st.number_input("Works to rank", min_value=3, max_value=60, value=20, step=1)
    with rank_col:
        rank_label = st.selectbox("Rank by", ["ROI evidence", "Listing quality"])
    controls = st.columns([1, 1, 3])
    with controls[0]:
        allow_live = st.toggle("Use live public sources", value=True)
    with controls[1]:
        if st.button("Refresh live data", icon=":material/refresh:", width="stretch"):
            load_live_buy_now.clear()
            st.rerun()
    with controls[2]:
        st.caption("Read-only public endpoints only. No login, bid, order, or purchase. Cache: 5 minutes.")

if not art_types:
    st.warning("Select at least one art type to build the list.", icon=":material/info:")
    st.stop()

feed = _dict(load_live_buy_now(limit=int(limit), max_price_usd=float(max_price) if max_price > 0 else None, art_types=list(art_types), offline=not allow_live, rank_by="roi" if rank_label == "ROI evidence" else "value"))
listings = [item for item in _list(feed.get("listings")) if isinstance(item, dict)]
if not listings:
    st.warning("No verified live asking prices are available for this selection. Nothing is estimated or invented to fill the gap.", icon=":material/search_off:")
    for gap in _list(feed.get("coverage_gaps")):
        st.markdown(f"- {gap}")
    st.stop()

top = listings[0]
top_roi = max((_roi(item) for item in listings), key=lambda roi: _score(roi.get("score")), default={})
with st.container(horizontal=True):
    st.metric("Matching listings in source", int(feed.get("total_available") or 0), border=True)
    st.metric("Ranked on this page", len(listings), border=True)
    st.metric("Top ROI score", f"{_score(top_roi.get('score')):g}/100", border=True)
    st.metric("Top ask", usd(top.get("asking_price_usd")), border=True)
    st.metric("Top benchmark gap", roi_gap_label(top_roi.get("gap_pct")), border=True)
    st.metric("Retrieved", short_text(human_time(feed.get("retrieved_at")), 19), border=True)

save_col, save_note_col = st.columns([1.2, 3], vertical_alignment="center")
with save_col:
    if st.button("Save snapshot to ledger", icon=":material/bookmark_add:", width="stretch"):
        cfg = load_config().ensure()
        db = Database(cfg.db_path)
        try:
            saved = record_feed(db, feed)
        finally:
            db.close()
        load_ledger_observations.clear()
        st.success(f"Saved {saved} observation(s) to the opportunity ledger.")
with save_note_col:
    st.caption("Appends this live snapshot with its source URLs and retrieval timestamps to your local SQLite ledger.")

st.subheader("Strongest live ROI evidence in each art type", anchor=False, icon=":material/category:")
type_leaders = _dict(feed.get("type_leaders"))
selected_types = [item for item in ART_TYPES if item in art_types]
type_columns = st.columns(len(selected_types))
for column, art_type in zip(type_columns, selected_types):
    with column:
        with st.container(border=True, height="stretch"):
            item = _dict(type_leaders.get(art_type))
            st.markdown(f"**{art_type}**")
            if not item:
                st.caption("No priced listing in this snapshot.")
                continue
            roi = _roi(item)
            img = text(item.get("image_url"), "")
            if img.startswith(("http://", "https://")):
                if _PIL_AVAILABLE:
                    st.image(img)
            st.markdown(f"**{short_text(text(item.get('artist')), 28)}**")
            title_text = short_text(item.get("title"), 54)
            title_url = str(item.get("source_url"), "")
            title_display = f"[{title_text}]({title_url})" if title_url else title_text
            st.markdown(title_display)
            st.metric("Ask", usd(item.get("asking_price_usd")), border=True)
            st.metric("ROI", f"{_score(roi.get('score')):g}/100", border=True)
            st.caption(roi_gap_label(roi.get("gap_pct")))
            url = text(item.get("source_url"), "")
            if url.startswith(("http://", "https://")):
                st.link_button("Open listing", url, icon=":material/open_in_new:", width="stretch")
st.caption("Type leaders come from the full retrieved set, not only the global table below.")

st.subheader("Ranked list with visible math", anchor=False, icon=":material/leaderboard:")
frame = live_listing_frame(listings)
# Display as markdown table to avoid pyarrow dependency
# st.dataframe requires pyarrow which is unavailable on Python 3.15/arm64
if isinstance(frame, pd.DataFrame) and len(frame) > 0:
    # Build markdown table
    md = "| Rank | Artist | Title | Type | Asking price | ROI score | Value score | Signal |\n"
    md += "|-------|--------|-------|------|-------------|-----------|-------------|--------|\n"
    for _, row in frame.iterrows():
        md += (
            f"| {int(row.get('Rank', 0))} | "
            f"{text(row.get('Artist'), '')} | "
            f"{short_text(row.get('Title'), 40)} | "
            f"{text(row.get('Type'), '')} | "
            f"{usd(row.get('Asking price'))} | "
            f"{_score(row.get('ROI score')):.1f} | "
            f"{_score(row.get('Value score')):.1f} | "
            f"{text(row.get('Signal'), '')} |\n"
        )
    st.markdown(md)
else:
    st.info("No live opportunities available.", icon=":material/info:")
chart_score = "ROI score" if rank_label == "ROI evidence" else "Value score"
chart_name = "ROI signal" if rank_label == "ROI evidence" else "Value score"
# Display top listings as markdown table to avoid pyarrow dependency
# st.echarts_chart internally requires pyarrow which is unavailable on Python 3.15/arm64
top_n = min(12, len(frame))
if top_n > 0:
    top_frame = frame.head(top_n)
    md = "| Rank | Artist | Title | ROI score | Value score |\n"
    md += "|-------|--------|-------|----------|------------|\n"
    for _, row in top_frame.iterrows():
        md += (
            f"| {int(row.get('Rank', 0))} | "
            f"{text(row.get('Artist'), '')} | "
            f"{short_text(row.get('Title'), 30)} | "
            f"{_score(row.get('ROI score')):.1f} | "
            f"{_score(row.get('Value score')):.1f} |\n"
        )
    st.markdown(md)
else:
    st.info("No live opportunities available.", icon=":material/info:")
st.caption(f"Source: {text(feed.get('source_label'))}. Retrieved {human_time(feed.get('retrieved_at'))}. Asking prices can change or sell at any time.")

st.subheader("Why these are the strongest live opportunities", anchor=False, icon=":material/fact_check:")
for index, item in enumerate(listings[: min(8, len(listings))], start=1):
    roi = _roi(item)
    with st.expander(
        f"#{index} {text(item.get('artist'))} - {short_text(item.get('title'), 58)} · {usd(item.get('asking_price_usd'))} · ROI {_score(roi.get('score')):g}/100",
        expanded=(index == 1),
    ):
        # Clickable title link
        title_text = short_text(item.get("title"), 58)
        title_url = str(item.get("source_url"), "")
        title_display = f"[{title_text}]({title_url})" if title_url else title_text
        st.markdown(title_display)
        top_cols = st.columns([1, 2.2])
        with top_cols[0]:
            img = text(item.get("image_url"), "")
            if img.startswith(("http://", "https://")):
                if _PIL_AVAILABLE:
                    st.image(img)
            source_url = text(item.get("source_url"), "")
            if source_url.startswith(("http://", "https://")):
                st.link_button("Open the live listing", source_url, icon=":material/open_in_new:", type="primary", width="stretch")
        with top_cols[1]:
            st.markdown(f"{signal_badge(item.get('signal_type'))} {confidence_badge(item.get('confidence'))} :gray-badge[{text(roi.get('label'), 'unscored')}]")
            m1, m2, m3 = st.columns(3)
            m1.metric("Published ask", usd(item.get("asking_price_usd")), border=True)
            m2.metric("ROI signal", f"{_score(roi.get('score')):g}/100", border=True)
            m3.metric("Ask vs live benchmark", roi_gap_label(roi.get("gap_pct")), border=True)
            st.markdown("**Why this ranks here**")
            st.write(text(item.get("why"), "No rationale recorded."))

        d1, d2 = st.columns(2)
        with d1:
            st.markdown("**ROI math and caveats**")
            # Display ROI breakdown as markdown to avoid pyarrow dependency
            # st.dataframe requires pyarrow which is unavailable on Python 3.15/arm64
            brf = roi_breakdown_frame(roi)
            if isinstance(brf, pd.DataFrame) and len(brf) > 0:
                md = "| Criterion | Points | Maximum |\n"
                md += "|-----------|--------|---------|\n"
                for _, r in brf.iterrows():
                    md += f"| {r['Criterion']} | {r['Points']} | {r['Maximum']} |\n"
                st.markdown(md)
            else:
                st.info("No ROI breakdown data.", icon=":material/info:")
            st.caption(text(roi.get("method"), "No ROI method recorded."))
            for caveat in _list(roi.get("caveats")):
                st.caption(f"Caveat: {caveat}")
        with d2:
            st.markdown("**Live comparable benchmark**")
            # Display benchmark frame as markdown to avoid pyarrow dependency
            # st.table requires pyarrow which is unavailable on Python 3.15/arm64
            bf = benchmark_frame(_dict(item.get("benchmark")), roi)
            if isinstance(bf, pd.DataFrame) and len(bf) > 0:
                md = "| Measure | Value |\n"
                md += "|---------|-------|\n"
                for _, row in bf.iterrows():
                    md += f"| {row['Measure']} | {row['Value']} |\n"
                st.markdown(md)
            else:
                st.info("No benchmark data available.", icon=":material/info:")
            st.markdown("**Listing-quality math**")
            # Display score breakdown as markdown to avoid pyarrow dependency
            # st.dataframe requires pyarrow which is unavailable on Python 3.15/arm64
            sbf = score_breakdown_frame(_dict(item.get("score_breakdown")))
            if isinstance(sbf, pd.DataFrame) and len(sbf) > 0:
                md2 = "| Criterion | Points | Maximum |\n"
                md2 += "|-----------|--------|---------|\n"
                for _, r in sbf.iterrows():
                    md2 += f"| {r['Criterion']} | {r['Points']} | {r['Maximum']} |\n"
                st.markdown(md2)
            else:
                st.info("No score breakdown data available.", icon=":material/info:")
            st.caption(text(item.get("scoring_method"), "No scoring method recorded."))

        st.markdown("**Where, when, and how to purchase**")
        # Display purchase frame as markdown to avoid pyarrow dependency
        # st.table requires pyarrow which is unavailable on Python 3.15/arm64
        pf = purchase_frame(item)
        if isinstance(pf, pd.DataFrame) and len(pf) > 0:
            # Build markdown table
            md = "| Step | Detail |\n"
            md += "|------|--------|\n"
            for _, row in pf.iterrows():
                md += f"| {row['Step']} | {row['Detail']} |\n"
            st.markdown(md)
        else:
            st.info("No purchase information available.", icon=":material/info:")
        # Display evidence rows as markdown to avoid pyarrow dependency
        # st.table requires pyarrow which is unavailable on Python 3.15/arm64
        er = evidence_rows(item.get("evidence"))
        if isinstance(er, pd.DataFrame) and len(er) > 0:
            # Build markdown table
            md2 = "| Claim | Source | Retrieved | Access |\n"
            md2 += "|-------|--------|-----------|--------|\n"
            for _, row in er.iterrows():
                md2 += f"| {row['Claim']} | {row['Source']} | {row['Retrieved']} | {row['Access']} |\n"
            st.markdown(md2)
        else:
            st.info("No evidence available.", icon=":material/info:")
        with st.expander("Art-historical and evidence note", icon=":material/school:"):
            st.write(text(item.get("art_historical_note"), "No note recorded."))
        st.markdown("**What is still unknown**")
        gaps = [str(gap) for gap in _list(item.get("coverage_gaps"))]
        if gaps:
            for gap in gaps:
                st.markdown(f"- {gap}")
        else:
            st.caption("No listing-specific gaps recorded.")
        st.caption(f"Price retrieved {human_time(item.get('retrieved_at'))}. Availability is not guaranteed until checkout.")

with st.expander("Live sources and named coverage gaps", icon=":material/info:"):
    # Display live sources as markdown table to avoid pyarrow dependency
    # st.dataframe requires pyarrow which is unavailable on Python 3.15/arm64
    sources_df = live_source_frame(feed.get("sources"))
    if isinstance(sources_df, pd.DataFrame) and len(sources_df) > 0:
        # Build markdown table
        md = "| Source | Role | Status | Retrieved | URL |\n"
        md += "|--------|------|--------|-----------|-----|\n"
        for _, row in sources_df.iterrows():
            url = row["URL"]
            md += f"| {row['Source']} | {row['Role']} | {row['Status']} | {row['Retrieved']} | [link]({url}) |\n"
        st.markdown(md)
    else:
        st.info("No live sources available.", icon=":material/info:")
    st.markdown("**Limits and named coverage gaps**")
    for gap in _list(feed.get("coverage_gaps")):
        st.markdown(f"- {gap}")
    st.caption(text(feed.get("note")))
    st.caption(f"FX reference: {source_link(feed.get('fx_url'))} · {text(feed.get('fx_date'), 'unavailable')}")

st.caption("Research and education only - not financial advice. A high ROI signal means 'worth verifying next against live comparables', not 'buy now'.")
