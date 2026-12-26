"""Browse timestamped opportunity ledger observations."""

from __future__ import annotations

from datetime import date
from typing import Any

import streamlit as st

from artscope.config import load_config
from artscope.ledger import diff_observations, export_csv, export_json, summarize_ledger
from ui.data import load_ledger_observations
from ui.theme import hero, inject_style


def _money(value: Any) -> str:
    try:
        return f"${float(value):,.0f}"
    except (TypeError, ValueError):
        return "Not published"


def _text(value: Any, fallback: str = "Not recorded") -> str:
    result = str(value or "").strip()
    return result or fallback


def _observed_date(row: dict[str, Any]) -> date | None:
    try:
        return date.fromisoformat(str(row.get("observed_at") or "")[:10])
    except ValueError:
        return None


def _change_page(delta: int, total_pages: int) -> None:
    current = int(st.session_state.get("ledger_page", 1))
    st.session_state["ledger_page"] = max(1, min(total_pages, current + delta))


inject_style()
hero(
    "Opportunity ledger",
    "Track what changed, when, and from which source.",
    "Browse append-only observations of live public listings, published estimate bands, "
    "visible comparable counts, and anomaly flags. Each observation keeps its own source timestamps.",
    "Liquidity indicators describe observable comparable evidence; they are not resale guarantees.",
)

home = str(load_config().home)
observations = load_ledger_observations(home, limit=1000)
if not observations:
    st.info(
        "The ledger is empty. From a project shell, run `artscope ledger snapshot` "
        "to record a live public-source snapshot.",
        icon=":material/inventory_2:",
    )
    st.stop()

artists = sorted({_text(row.get("artist"), "Unknown artist") for row in observations})
flag_names = sorted({str(flag) for row in observations for flag in row.get("anomaly_flags", [])})
dated = [value for row in observations if (value := _observed_date(row)) is not None]
min_observed = min(dated) if dated else date.today()
max_observed = max(dated) if dated else date.today()
with st.container(border=True):
    query_col, artist_col, anomaly_col, band_col = st.columns([2, 1.2, 1.3, 1.2])
    with query_col:
        query = st.text_input("Search artist or title", placeholder="Search ledger")
    with artist_col:
        artist_filter = st.selectbox("Artist", ["All artists", *artists])
    with anomaly_col:
        anomaly_filter = st.selectbox("Anomaly", ["All observations", *flag_names])
    with band_col:
        band_filter = st.selectbox("Estimate band", ["Any", "Published", "Missing"])
    date_range = st.date_input(
        "Observed date range",
        value=(min_observed, max_observed),
        min_value=min_observed,
        max_value=max_observed,
    )
    page_size = st.selectbox("Observations per page", [10, 25, 50, 100], index=1)

if isinstance(date_range, tuple) and len(date_range) == 2:
    date_start, date_end = date_range
else:
    date_start = date_end = date_range if isinstance(date_range, date) else min_observed

filtered = []
needle = query.casefold().strip()
for row in observations:
    if artist_filter != "All artists" and row.get("artist") != artist_filter:
        continue
    if needle and needle not in f"{row.get('artist', '')} {row.get('title', '')}".casefold():
        continue
    flags = [str(flag) for flag in row.get("anomaly_flags", [])]
    if anomaly_filter != "All observations" and anomaly_filter not in flags:
        continue
    has_band = row.get("estimate_low_usd") is not None or row.get("estimate_high_usd") is not None
    if band_filter == "Published" and not has_band:
        continue
    if band_filter == "Missing" and has_band:
        continue
    observed_date = _observed_date(row)
    if observed_date is None or not date_start <= observed_date <= date_end:
        continue
    filtered.append(row)

export_col, format_note_col = st.columns([1, 3], vertical_alignment="center")
with export_col:
    st.download_button(
        "Export filtered CSV",
        data=export_csv(filtered),
        file_name="artscope-ledger-filtered.csv",
        mime="text/csv",
        key="ledger_export_csv",
        width="stretch",
    )
with format_note_col:
    st.download_button(
        "Export filtered JSON",
        data=export_json(filtered),
        file_name="artscope-ledger-filtered.json",
        mime="application/json",
        key="ledger_export_json",
        width="stretch",
    )

summary = summarize_ledger(filtered)
changes = diff_observations(filtered)
total_pages = max(1, (len(filtered) + int(page_size) - 1) // int(page_size))
current_page = max(1, min(total_pages, int(st.session_state.get("ledger_page", 1))))
st.session_state["ledger_page"] = current_page
start = (current_page - 1) * int(page_size)
page_rows = filtered[start:start + int(page_size)]
with st.container(horizontal=True):
    st.metric("Stored observations", len(observations), border=True)
    st.metric("Matching", len(filtered), border=True)
    st.metric("Unique works", summary["unique_opportunities"], border=True)
    st.metric("Detected changes", summary["detected_changes"], border=True)
    st.metric("With anomaly flags", sum(bool(row.get("anomaly_flags")) for row in page_rows), border=True)

if changes:
    with st.expander(f"Observed changes ({len(changes)})", expanded=False, icon=":material/compare_arrows:"):
        for delta in changes[:20]:
            ask_delta = delta.get("asking_delta_usd")
            ask_part = (
                f"ask {_money(delta.get('previous_asking_price_usd'))} → {_money(delta.get('asking_price_usd'))} "
                f"({ask_delta:+,.0f} USD, {delta.get('asking_delta_pct'):+.2f}%)"
                if ask_delta is not None and delta.get("asking_delta_pct") is not None
                else f"ask {_money(delta.get('asking_price_usd'))}"
            )
            extras: list[str] = []
            if delta.get("new_anomaly_flags"):
                extras.append("new flags: " + ", ".join(delta["new_anomaly_flags"]))
            if delta.get("cleared_anomaly_flags"):
                extras.append("cleared flags: " + ", ".join(delta["cleared_anomaly_flags"]))
            if delta.get("previous_liquidity") != delta.get("liquidity"):
                extras.append(f"liquidity {delta.get('previous_liquidity')} → {delta.get('liquidity')}")
            detail = f" · {'; '.join(extras)}" if extras else ""
            st.markdown(
                f"- **{delta['artist']} — {delta['title']}** ({delta['previous_observed_at']} → "
                f"{delta['observed_at']}): {ask_part}{detail}"
            )

prev_col, page_col, next_col = st.columns([1, 2, 1])
with prev_col:
    st.button(
        "Previous", disabled=current_page <= 1, key="ledger_previous",
        on_click=_change_page, args=(-1, total_pages),
    )
with page_col:
    st.caption(f"Page {current_page} of {total_pages} · showing {len(page_rows)} of {len(filtered)} matching observations")
with next_col:
    st.button(
        "Next", disabled=current_page >= total_pages, key="ledger_next",
        on_click=_change_page, args=(1, total_pages),
    )

if not page_rows:
    st.info("No ledger observations match these filters.", icon=":material/search_off:")
    st.stop()

for index, row in enumerate(page_rows):
    artist = _text(row.get("artist"), "Unknown artist")
    title = _text(row.get("title"), "Untitled")
    price = _money(row.get("asking_price_usd"))
    observed = _text(row.get("observed_at"))
    with st.expander(f"{artist} — {title} · {price} · {observed}", expanded=(index == 0)):
        summary_col, liquidity_col = st.columns([1.2, 1])
        with summary_col:
            st.markdown(f"**Published asking price:** {price}")
            st.markdown(
                f"**Comparable estimate band:** {_money(row.get('estimate_low_usd'))} – "
                f"{_money(row.get('estimate_high_usd'))}"
            )
            st.caption(f"Band basis: {_text(row.get('estimate_basis'))}")
            st.caption(f"Observed: {observed}")
            title_text = str(row.get("title", "")) if row.get("title") else ""
            title_url = str(row.get("source_url") or "") if row.get("source_url") else ""
            title_display = f"[{title_text}]({title_url})" if title_url else title_text
            st.markdown(title_display)
        with liquidity_col:
            liquidity = row.get("liquidity") if isinstance(row.get("liquidity"), dict) else {}
            st.markdown(f"**Liquidity evidence:** {_text(liquidity.get('indicator'))}")
            st.caption(_text(liquidity.get("basis")))
            st.markdown(
                f"Visible realized records: {int(liquidity.get('visible_realized_count') or 0)}  "
                f"· estimate only: {int(liquidity.get('estimate_only_count') or 0)}  "
                f"· hidden results: {int(liquidity.get('hidden_result_count') or 0)}  "
                f"· listed quantity: {int(liquidity.get('available_quantity') or 0)}"
            )

        flags = [str(flag) for flag in row.get("anomaly_flags", [])]
        st.markdown("**Anomaly and risk flags**")
        if flags:
            for flag in flags:
                st.warning(flag, icon=":material/flag:")
        else:
            st.caption("No anomaly flags recorded for this observation.")

        st.markdown("**Timestamped source evidence**")
        evidence = [item for item in row.get("evidence", []) if isinstance(item, dict)]
        if not evidence:
            st.caption("No linked source evidence was recorded.")
        for item in evidence:
            source_url = str(item.get("source_url") or "")
            claim = _text(item.get("claim"))
            retrieved = _text(item.get("retrieved_at"))
            if source_url.startswith(("http://", "https://")):
                st.markdown(f"- [{claim}]({source_url}) · retrieved {retrieved}")
            else:
                st.markdown(f"- {claim} · retrieved {retrieved} · URL unavailable")
