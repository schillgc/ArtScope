"""Best current opportunities, ranked only from live public market sources."""

from __future__ import annotations

from typing import Any

import pandas as pd

import streamlit as st

from ui.data import load_live_buy_now
from ui.format import (
    benchmark_frame,
    confidence_badge,
    human_time,
    live_listing_frame,
    live_source_frame,
    purchase_frame,
    roi_breakdown_frame,
    roi_gap_label,
    short_text,
    signal_badge,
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
    "Best current opportunities",
    "Live asks with the strongest comparable evidence.",
    "Ranked from published seller asks and live same-artist/same-medium market comparables. "
    "Each card shows the math, the caveats, and exactly where to buy.",
    "Research and education only - not financial advice. No seed or illustrative prices.",
)

with st.container(border=True):
    type_col, price_col, limit_col, live_col = st.columns([2, 1, 1, 1.1])
    with type_col:
        art_types = st.multiselect("Art types", ART_TYPES, default=list(ART_TYPES), key="opps_art_types")
    with price_col:
        max_price = st.number_input("Max ask (USD, 0 = any)", min_value=0, value=0, step=1000, key="opps_max_price")
    with limit_col:
        limit = st.number_input("Opportunities", min_value=3, max_value=30, value=10, step=1, key="opps_limit")
    with live_col:
        allow_live = st.toggle("Use live public sources", value=True, key="opps_allow_live")
        if st.button("Refresh", icon=":material/refresh:", width="stretch", key="opps_refresh"):
            load_live_buy_now.clear()
            st.rerun()

if not art_types:
    st.warning("Select at least one art type.", icon=":material/info:")
    st.stop()

feed = _dict(load_live_buy_now(limit=int(limit), max_price_usd=float(max_price) if max_price > 0 else None, art_types=list(art_types), offline=not allow_live, rank_by="roi"))
listings = [item for item in _list(feed.get("listings")) if isinstance(item, dict)]

if not listings:
    st.warning("No live opportunity can be justified right now. No seed or invented listing is substituted.", icon=":material/search_off:")
    for gap in _list(feed.get("coverage_gaps")):
        st.markdown(f"- {gap}")
    st.stop()

top_roi = max((_roi(item) for item in listings), key=lambda roi: _score(roi.get("score")), default={})
with st.container(horizontal=True):
    st.metric("Live listings found", int(feed.get("total_available") or 0), border=True)
    st.metric("Ranked here", len(listings), border=True)
    st.metric("Top ROI score", f"{_score(top_roi.get('score')):g}/100", border=True)
    st.metric("Top gap", roi_gap_label(top_roi.get("gap_pct")), border=True)
    st.metric("Retrieved", short_text(human_time(feed.get("retrieved_at")), 19), border=True)

st.subheader("Ranked live opportunities", anchor=False, icon=":material/leaderboard:")
frame = live_listing_frame(listings)
# Display as markdown table to avoid pyarrow dependency
# st.dataframe requires pyarrow which is unavailable on Python 3.15/arm64
if isinstance(frame, pd.DataFrame) and len(frame) > 0:
    # Build markdown table
    md = "| Rank | Artist | Title | Type | Asking price | ROI score | Value score | Signal |\n"
    md += "|-------|--------|-------|------|-------------|-----------|-------------|--------|\n"
    for _, row in frame.iterrows():
        title_val = str(row.get("Title", "")) if row.get("Title") else ""
        title_url = str(row.get("Listing", "")) if row.get("Listing") else ""
        title_md = f"[{title_val}]({title_url})" if title_url else title_val
        md += (
            f"| {int(row.get('Rank', 0))} | "
            f"{text(row.get('Artist'), '')} | "
            f"{title_md} | "
            f"{text(row.get('Type'), '')} | "
            f"{usd(row.get('Asking price'))} | "
            f"{_score(row.get('ROI score')):.1f} | "
            f"{_score(row.get('Value score')):.1f} | "
            f"{text(row.get('Signal'), '')} |\n"
        )
    st.markdown(md)
else:
    st.info("No live opportunities available.", icon=":material/info:")

st.subheader("Purchase-ready evidence cards", anchor=False, icon=":material/fact_check:")
for index, item in enumerate(listings[: min(6, len(listings))], start=1):
    roi = _roi(item)
    with st.container(border=True):
        img_col, body_col = st.columns([1, 2.2], vertical_alignment="top")
        with img_col:
            image_url = text(item.get("image_url"), "")
            if image_url.startswith(("http://", "https://")):
                if _PIL_AVAILABLE:
                    st.image(image_url)
            st.metric("Published ask", usd(item.get("asking_price_usd")), border=True)
            st.metric("ROI signal", f"{_score(roi.get('score')):g}/100", border=True)
            st.metric("Ask vs benchmark", roi_gap_label(roi.get("gap_pct")), border=True)
            source_url = text(item.get("source_url"), "")
            if source_url.startswith(("http://", "https://")):
                st.link_button("Open live listing", source_url, icon=":material/open_in_new:", type="primary", width="stretch")
        with body_col:
            with st.container(horizontal=True, vertical_alignment="center"):
                st.markdown(f"### #{index} {text(item.get('artist'))}")
                st.markdown(signal_badge(item.get("signal_type")))
                st.markdown(confidence_badge(item.get("confidence")))
                st.markdown(f":gray-badge[{text(roi.get('label'), 'unscored')}]")
            title_text = short_text(item.get("title"), 120)
            title_url = str(item.get("source_url"), "")
            title_display = f"[{title_text}]({title_url})" if title_url else title_text
            st.markdown(title_display)
            st.markdown("**Why this ranks here**")
            st.write(text(item.get("why"), "No rationale recorded."))
            d1, d2 = st.columns(2)
            with d1:
                st.markdown("**ROI math**")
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
            with st.expander("Evidence, narrative, and gaps"):
                for caveat in _list(roi.get("caveats"))[:5]:
                    st.caption(f"Caveat: {caveat}")
                st.write(text(item.get("art_historical_note"), "No note recorded."))
                for gap in _list(item.get("coverage_gaps"))[:8]:
                    st.markdown(f"- {gap}")

with st.expander("Live sources and named limits", icon=":material/info:"):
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
    for gap in _list(feed.get("coverage_gaps")):
        st.markdown(f"- {gap}")

st.caption("A high ROI signal means 'verify this against live comparables next', not 'buy now'. Confirm condition, provenance, title, shipping, taxes, and returns with the seller before purchase.")
