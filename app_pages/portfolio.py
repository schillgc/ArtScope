"""Local-first private collection and portfolio tracker."""

from __future__ import annotations

import streamlit as st

from artscope.config import load_config
from artscope.db import Database
from artscope.portfolio import (
    ALLOWED_PROVENANCE_STATUS,
    add_holding,
    export_portfolio_csv,
    export_portfolio_json,
    remove_holding,
    summarize_portfolio,
)
from ui.format import usd
from ui.theme import hero, inject_style

inject_style()
hero(
    "Collection portfolio",
    "Track acquired works, cost basis, provenance status, and live marks.",
    "Store your private holdings locally in SQLite. ArtScope compares each work strictly "
    "against matching real observations in your opportunity ledger and leaves unmarked "
    "works explicitly unmarked rather than fabricating valuations.",
    "Local-first only — holdings never leave your machine.",
)

config = load_config()
with st.container(border=True):
    st.markdown("**Add or update a collection holding**")
    c1, c2, c3, c4 = st.columns([1.5, 1.5, 0.8, 1.1])
    with c1:
        artist = st.text_input("Artist", placeholder="e.g., Claude Monet")
    with c2:
        title = st.text_input("Title", placeholder="e.g., Study in Blue")
    with c3:
        year = st.text_input("Year", placeholder="e.g., 1904")
    with c4:
        medium = st.text_input("Medium", placeholder="e.g., Oil on canvas")
    d1, d2, d3, d4 = st.columns([1, 1, 1.1, 1.4])
    with d1:
        cost = st.number_input("Acquisition cost USD (0 = unrecorded)", min_value=0.0, value=0.0, step=1000.0)
    with d2:
        insurance = st.number_input("Insurance value USD (0 = unrecorded)", min_value=0.0, value=0.0, step=1000.0)
    with d3:
        prov_status = st.selectbox("Provenance status", list(ALLOWED_PROVENANCE_STATUS))
    with d4:
        acq_date = st.text_input("Acquisition date", placeholder="YYYY-MM-DD")
    source_url = st.text_input("Documentation / source URL (optional)", placeholder="https://...")
    notes = st.text_input("Notes (optional)", placeholder="Condition, storage, framing, or archive reference")
    if st.button("Save holding", type="primary", icon=":material/add_box:"):
        try:
            config.ensure()
            db = Database(config.db_path)
            try:
                add_holding(
                    db,
                    artist,
                    title,
                    year=year,
                    medium=medium,
                    acquisition_date=acq_date,
                    acquisition_cost_usd=cost if cost > 0 else None,
                    insurance_value_usd=insurance if insurance > 0 else None,
                    provenance_status=prov_status,
                    source_url=source_url,
                    notes=notes,
                )
            finally:
                db.close()
            st.success(f"Saved holding: {artist.strip()} — {title.strip()}.")
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))

if not config.db_path.is_file():
    st.info("No collection holdings saved yet. Add your first work above or use `artscope portfolio add`.", icon=":material/info:")
    st.stop()

db = Database(config.db_path)
try:
    summary = summarize_portfolio(db)
finally:
    db.close()

holdings = summary["holdings"]
with st.container(horizontal=True):
    st.metric("Holdings", summary["holding_count"], border=True)
    st.metric("Total cost basis", usd(summary["total_acquisition_cost_usd"]), border=True)
    st.metric("Insured value", usd(summary["total_insurance_value_usd"]), border=True)
    st.metric("Marked / Unmarked", f"{summary['marked_count']} / {summary['unmarked_count']}", border=True)
    if summary["unrealized_delta_usd"] is not None:
        st.metric("Unrealized delta (marked)", f"${summary['unrealized_delta_usd']:+,.0f}", border=True)

if not holdings:
    st.info("Your collection portfolio is currently empty.", icon=":material/inventory_2:")
    st.stop()

exp1, exp2 = st.columns(2)
with exp1:
    st.download_button(
        "Export portfolio CSV",
        data=export_portfolio_csv(holdings),
        file_name="artscope-portfolio.csv",
        mime="text/csv",
        key="portfolio_csv",
        width="stretch",
    )
with exp2:
    st.download_button(
        "Export portfolio JSON",
        data=export_portfolio_json(holdings),
        file_name="artscope-portfolio.json",
        mime="application/json",
        key="portfolio_json",
        width="stretch",
    )

st.subheader("Holdings", anchor=False, icon=":material/palette:")
md = "| Artist | Title | Medium | Cost Basis | Latest Mark | Provenance |\n"
md += "|---|---|---|---|---|---|\n"
for h in holdings:
    mark = h.get("latest_mark")
    mark_text = f"{usd(mark['mark_usd'])}" if mark else "unmarked"
    cost_text = usd(h.get("acquisition_cost_usd")) if h.get("acquisition_cost_usd") is not None else "unrecorded"
    md += f"| {h['artist']} | {h['title']} | {h.get('medium') or 'Unspecified'} | {cost_text} | {mark_text} | {h['provenance_status']} |\n"
st.markdown(md)

for h in holdings:
    with st.expander(f"{h['artist']} — {h['title']} ({h.get('year') or 'date unrecorded'})"):
        st.markdown(f"**Holding key:** `{h['holding_key']}`")
        st.markdown(f"**Provenance status:** `{h['provenance_status']}`")
        if h.get("notes"):
            st.write(h["notes"])
        if h.get("latest_mark"):
            m = h["latest_mark"]
            st.caption(f"Latest ledger mark: {usd(m['mark_usd'])} ({m['basis']}, observed {m['observed_at']})")
        else:
            st.caption("No matching observation in the local opportunity ledger (unmarked).")
        if st.button("Remove holding", key=f"rm_{h['holding_key']}", icon=":material/delete:"):
            db = Database(config.db_path)
            try:
                remove_holding(db, h["holding_key"])
            finally:
                db.close()
            st.rerun()

if summary["allocation_by_artist_usd"]:
    st.subheader("Allocation by artist (cost basis)", anchor=False, icon=":material/pie_chart:")
    for name, amount in summary["allocation_by_artist_usd"].items():
        st.markdown(f"- **{name}:** {usd(amount)}")
