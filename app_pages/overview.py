"""Landing page: strongest live ROI opportunity and source trail."""

from __future__ import annotations

from typing import Any

import pandas as pd

import streamlit as st

from ui.data import load_live_buy_now
from ui.format import (
    confidence_badge,
    human_time,
    live_source_frame,
    purchase_frame,
    roi_gap_label,
    short_text,
    signal_badge,
    text,
    usd,
)
from ui.theme import hero, inject_style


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
    "Live market intelligence",
    "Find art opportunities with visible evidence.",
    "Every ranked work is grounded in live public sources and the live comparable "
    "evidence reached from them: published asking prices, same-artist auction "
    "comparables, visible realized prices, creator authority, and FX rates.",
    "No synthetic seed lots, illustrative prices, or bundled point-in-time snapshots.",
)

feed = _dict(load_live_buy_now(limit=8, offline=False, rank_by="roi"))
listings = [item for item in _list(feed.get("listings")) if isinstance(item, dict)]
top_roi = max((_roi(item) for item in listings), key=lambda roi: _score(roi.get("score")), default={})

with st.container(horizontal=True, vertical_alignment="center"):
    st.badge("live public sources only", icon=":material/public:", color="green")
    st.badge(f"{len(_list(feed.get('sources')))} sources consulted", icon=":material/travel_explore:", color="primary")
    st.badge(f"{int(feed.get('total_available') or 0)} live asks found", icon=":material/sell:", color="orange")
    st.badge(f"retrieved {short_text(human_time(feed.get('retrieved_at')), 19)}", icon=":material/schedule:", color="blue")

with st.container(horizontal=True):
    st.metric("Top ROI score", f"{_score(top_roi.get('score')):g}/100", border=True)
    st.metric("Top ask", usd((listings[0] if listings else {}).get("asking_price_usd")), border=True)
    st.metric("Top benchmark gap", roi_gap_label(top_roi.get("gap_pct")), border=True)
    st.metric("Ranked now", len(listings), border=True)

st.subheader("Strongest live ROI opportunity", anchor=False, icon=":material/trending_up:")
if not listings:
    st.info(
        "No verified live asking price is available right now. No estimated listing is substituted; "
        "the named source limits are shown below.",
        icon=":material/search_off:",
    )
    for gap in _list(feed.get("coverage_gaps")):
        st.markdown(f"- {gap}")
else:
    top = listings[0]
    roi = _roi(top)
    image_url = text(top.get("image_url"), "")
    with st.container(border=True):
        media_col, body_col = st.columns([1.05, 1.8], vertical_alignment="top")
        with media_col:
            if image_url.startswith(("http://", "https://")):
                if _PIL_AVAILABLE:
                    st.image(image_url, caption=short_text(top.get("title"), 90))
            else:
                st.info("No public image URL was published for this listing.", icon=":material/image:")
            source_url = text(top.get("source_url"), "")
            if source_url.startswith(("http://", "https://")):
                st.link_button("Open the live listing", source_url, icon=":material/open_in_new:", type="primary", width="stretch")
        with body_col:
            with st.container(horizontal=True, vertical_alignment="center"):
                st.markdown(f"### {text(top.get('artist'))}")
                st.markdown(signal_badge(top.get("signal_type")))
                st.markdown(confidence_badge(top.get("confidence")))
                st.markdown(f":gray-badge[{text(roi.get('label'), 'unscored')}]")
            title_text = short_text(top.get("title"), 120)
            title_url = str(top.get("source_url"), "")
            title_display = f"[{title_text}]({title_url})" if title_url else title_text
            st.markdown(title_display)
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Published ask", usd(top.get("asking_price_usd")), border=True)
            m2.metric("ROI signal", f"{_score(roi.get('score')):g}/100", border=True)
            m3.metric("Ask vs benchmark", roi_gap_label(roi.get("gap_pct")), border=True)
            m4.metric("Benchmark", short_text(roi.get("benchmark_kind"), 32), border=True)
            st.markdown("**Why this is ranked here**")
            st.write(short_text(top.get("why"), 760))
            with st.expander("Where, when, and how to purchase", expanded=True, icon=":material/shopping_cart:"):
                # Display purchase info using markdown to avoid pyarrow dependency
                # st.table requires pyarrow which is unavailable on Python 3.15/arm64
                pf = purchase_frame(top)
                if isinstance(pf, pd.DataFrame) and len(pf) > 0:
                    # Build a simple Markdown table
                    md = "| Step | Detail |\n|------|--------|\n"
                    for _, row in pf.iterrows():
                        md += f"| {row['Step']} | {row['Detail']} |\n"
                    st.markdown(md)
                else:
                    st.info("No purchase information available.", icon=":material/info:")
                st.caption("Use the seller's own checkout. ArtScope never takes payment, places orders, or guarantees stock.")

    st.markdown("#### Other live opportunities")
    cards = st.columns(min(3, max(1, len(listings) - 1)))
    for idx, item in enumerate(listings[1:4]):
        with cards[idx % len(cards)]:
            with st.container(border=True, height="stretch"):
                roi = _roi(item)
                img = text(item.get("image_url"), "")
                if img.startswith(("http://", "https://")):
                    if _PIL_AVAILABLE:
                        st.image(img)
                st.markdown(f"**{text(item.get('artist'))}**")
                title_text = short_text(item.get("title"), 70)
                title_url = str(item.get("source_url"), "")
                title_display = f"[{title_text}]({title_url})" if title_url else title_text
                st.markdown(title_display)
                st.markdown(f"{usd(item.get('asking_price_usd'))} · ROI {_score(roi.get('score')):g}/100")
                st.caption(roi_gap_label(roi.get("gap_pct")))
                url = text(item.get("source_url"), "")
                if url.startswith(("http://", "https://")):
                    st.link_button("Open listing", url, icon=":material/open_in_new:", width="stretch")

    nav1, nav2 = st.columns(2)
    if nav1.button("See the full ranked list", icon=":material/star:", type="primary", width="stretch"):
        st.switch_page("app_pages/opportunities.py")
    if nav2.button("Inspect math, evidence, and purchase path", icon=":material/trending_up:", width="stretch"):
        st.switch_page("app_pages/live_picks.py")

with st.expander("Live sources and named gaps", icon=":material/info:"):
    # Display live sources as markdown table to avoid pyarrow dependency
    # st.dataframe requires pyarrow which is unavailable on Python 3.15/arm64
    sources_df = live_source_frame(feed.get("sources"))
    if isinstance(sources_df, pd.DataFrame) and len(sources_df) > 0:
        # Build markdown table
        md = "| Source | Role | Status | Retrieved | URL |\n"
        md += "|--------|------|--------|-----------|-----|\n"
        for _, row in sources_df.iterrows():
            # Truncate URL for display
            url = row["URL"]
            url_display = url[:50] + "..." if len(url) > 50 else url
            md += f"| {row['Source']} | {row['Role']} | {row['Status']} | {row['Retrieved']} | [link]({url}) |\n"
        st.markdown(md)
    else:
        st.info("No live sources available.", icon=":material/info:")
    for gap in _list(feed.get("coverage_gaps")):
        st.markdown(f"- {gap}")

st.caption("Live rankings use published asks and live comparables only. A high ROI signal means 'worth verifying next', not 'buy now'.")
