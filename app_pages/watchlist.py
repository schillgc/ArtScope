"""Manage the persistent artist watchlist, scan alerts, and compute net break-even costs."""

from __future__ import annotations

import streamlit as st

from artscope.config import load_config
from artscope.db import Database
from artscope.digest import (
    build_digest,
    render_digest_html,
    render_digest_json,
    render_digest_markdown,
)
from artscope.valuation.costs import calculate_costs
from artscope.watchlist import add_watch, remove_watch, scan_alerts
from ui.data import load_watchlist_entries
from ui.theme import hero, inject_style

inject_style()
hero(
    "Watchlist & alerts",
    "Monitor targets, catch price drops, and price real all-in costs.",
    "Track target artists against your rolling opportunity ledger, generate shareable "
    "market digests, and calculate buyer's premium, tax, shipping, and holding break-even.",
    "All alerts come strictly from stored observations. Cost inputs are explicit user assumptions.",
)

config = load_config()
home = str(config.home)

with st.container(border=True):
    st.markdown("**Add or update a watched artist**")
    c1, c2, c3, c4 = st.columns([1.8, 1, 0.9, 1.8])
    with c1:
        artist_input = st.text_input("Artist name", placeholder="e.g., Hilma af Klint")
    with c2:
        max_price_input = st.number_input("Max ask USD (0 = any)", min_value=0.0, value=0.0, step=1000.0)
    with c3:
        drop_pct_input = st.number_input("Min drop %", min_value=0.0, max_value=99.0, value=10.0, step=1.0)
    with c4:
        note_input = st.text_input("Note (optional)", placeholder="Medium, period, or rationale")
    if st.button("Save watch rule", type="primary", icon=":material/bookmark_add:"):
        try:
            config.ensure()
            db = Database(config.db_path)
            try:
                add_watch(
                    db,
                    artist_input,
                    max_price_usd=max_price_input if max_price_input > 0 else None,
                    min_drop_pct=drop_pct_input,
                    note=note_input,
                )
            finally:
                db.close()
            load_watchlist_entries.clear()
            st.success(f"Saved watchlist rule for {artist_input.strip()}.")
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))

entries = load_watchlist_entries(home)
digest: dict = {"summary": {}, "changes": [], "alerts": []}
alerts: list[dict] = []
if config.db_path.is_file():
    db = Database(config.db_path)
    try:
        digest = build_digest(db, limit=1000)
        alerts = scan_alerts(db, limit=1000)["alerts"]
    finally:
        db.close()

summary = digest.get("summary") or {}
with st.container(horizontal=True):
    st.metric("Watched artists", len(entries), border=True)
    st.metric("Active alerts", len(alerts), border=True)
    st.metric("Ledger observations", summary.get("total_observations", 0), border=True)
    st.metric("Price drops detected", summary.get("price_drops", 0), border=True)

st.subheader("Watched artists", anchor=False, icon=":material/visibility:")
if not entries:
    st.info("No artists are on your watchlist yet. Add one above or via `artscope watchlist add`.", icon=":material/info:")
else:
    for entry in entries:
        cap = f"${entry['max_price_usd']:,.0f}" if entry.get("max_price_usd") is not None else "Any"
        col_text, col_rm = st.columns([4, 1], vertical_alignment="center")
        with col_text:
            note_suffix = f" · {entry['note']}" if entry.get("note") else ""
            st.markdown(f"**{entry['artist']}** — Max ask: {cap} · Drop alert: ≥ {entry['min_drop_pct']:g}%{note_suffix}")
        with col_rm:
            if st.button("Remove", key=f"rm_{entry['artist_key']}", icon=":material/delete:", width="stretch"):
                db = Database(config.db_path)
                try:
                    remove_watch(db, entry["artist"])
                finally:
                    db.close()
                load_watchlist_entries.clear()
                st.rerun()

st.subheader("Active alerts", anchor=False, icon=":material/notifications_active:")
if not alerts:
    st.caption("No active ceiling breaches, price drops, or anomaly alerts right now.")
else:
    for alert in alerts:
        url = str(alert.get("source_url") or "")
        suffix = f" · [source]({url})" if url.startswith(("http://", "https://")) else ""
        st.warning(
            f"**[{alert['kind']}] {alert['artist']} — {alert['title']}**: "
            f"{alert['detail']} ({alert.get('observed_at', '')}){suffix}",
            icon=":material/flag:",
        )

st.subheader("Export market digest", anchor=False, icon=":material/download:")
d1, d2, d3 = st.columns(3)
with d1:
    st.download_button(
        "Download Markdown digest",
        data=render_digest_markdown(digest),
        file_name="artscope-digest.md",
        mime="text/markdown",
        key="digest_md",
        width="stretch",
    )
with d2:
    st.download_button(
        "Download HTML digest",
        data=render_digest_html(digest),
        file_name="artscope-digest.html",
        mime="text/html",
        key="digest_html",
        width="stretch",
    )
with d3:
    st.download_button(
        "Download JSON digest",
        data=render_digest_json(digest),
        file_name="artscope-digest.json",
        mime="application/json",
        key="digest_json",
        width="stretch",
    )

with st.expander("All-in acquisition & break-even calculator", expanded=True, icon=":material/calculate:"):
    st.caption("Every fee below is an explicit user input — ArtScope never guesses house-specific fee schedules.")
    p1, p2, p3, p4 = st.columns(4)
    with p1:
        calc_price = st.number_input("Hammer or ask (USD)", min_value=1.0, value=10000.0, step=500.0)
        calc_bp = st.number_input("Buyer's premium (%)", min_value=0.0, value=0.0, step=1.0)
    with p2:
        calc_tax = st.number_input("Sales / import tax (%)", min_value=0.0, value=0.0, step=0.5)
        calc_ship = st.number_input("Shipping & insurance (USD)", min_value=0.0, value=0.0, step=100.0)
    with p3:
        calc_cons = st.number_input("Framing / conservation (USD)", min_value=0.0, value=0.0, step=100.0)
        calc_sell = st.number_input("Resale commission (%)", min_value=0.0, max_value=99.0, value=0.0, step=1.0)
    with p4:
        calc_years = st.number_input("Holding period (years)", min_value=0.0, value=3.0, step=1.0)
        calc_target = st.number_input("Target resale USD (0 = skip)", min_value=0.0, value=0.0, step=1000.0)
    calc_hold = st.number_input("Annual holding / storage cost (USD)", min_value=0.0, value=0.0, step=50.0)

    breakdown = calculate_costs(
        calc_price,
        buyers_premium_pct=calc_bp,
        tax_pct=calc_tax,
        shipping_and_insurance_usd=calc_ship,
        framing_and_conservation_usd=calc_cons,
        seller_commission_pct=calc_sell,
        holding_years=calc_years,
        annual_holding_cost_usd=calc_hold,
        target_resale_usd=calc_target if calc_target > 0 else None,
    )
    with st.container(horizontal=True):
        st.metric("All-in acquisition cost", f"${breakdown.total_acquisition_cost_usd:,.2f}", border=True)
        st.metric("Total economic cost", f"${breakdown.total_economic_cost_usd:,.2f}", border=True)
        st.metric("Break-even resale", f"${breakdown.breakeven_resale_usd:,.2f}", border=True)
        if breakdown.net_roi_pct is not None:
            st.metric("Net ROI", f"{breakdown.net_roi_pct:+.2f}%", border=True)
            if breakdown.annualized_roi_pct is not None:
                st.metric("Annualized ROI (CAGR)", f"{breakdown.annualized_roi_pct:+.2f}%", border=True)
