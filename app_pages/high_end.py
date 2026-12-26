"""High-end, blue-chip ($1M+), and trophy ($10M+) live fine-art auction explorer."""

from __future__ import annotations

from typing import Any

import streamlit as st

from artscope.config import load_config
from artscope.db import Database
from artscope.high_end import HIGH_END_TIERS, HighEndLot
from artscope.ledger import record_feed
from artscope.live_listings import ART_TYPES
from ui.data import load_high_end_feed, load_ledger_observations
from ui.format import human_time, short_text, usd
from ui.theme import hero, inject_style


def _fmt_nominal(low: Any, high: Any, currency: str) -> str:
    if low is None and high is None:
        return "Unpublished"
    parts = []
    if low is not None:
        parts.append(f"{float(low):,.0f}")
    if high is not None:
        parts.append(f"{float(high):,.0f}")
    return f"{currency} " + " – ".join(parts)


inject_style()
hero(
    "Blue-chip & trophy art",
    "Explore major ($500k+), blue-chip ($1M+), and trophy ($10M+) fine art.",
    "Sotheby's Buy Now carries very few paintings above $100k. This view queries the public "
    "auction-lot index (prod_lots) across Paintings, Sculptures, Works on Paper, Prints, "
    "Photographs, and Mixed Media with nominal + ECB USD estimates and visible realized prices.",
    "Price-neutral scoring: museum-grade works are never penalized for high value. Hidden results stay labeled ResultHidden.",
)

tier_labels = {label: key for key, (label, _) in HIGH_END_TIERS.items()}
with st.container(border=True):
    c1, c2, c3, c4 = st.columns([1.4, 1.1, 1.4, 0.9])
    with c1:
        tier_label = st.selectbox(
            "Market tier",
            list(tier_labels.keys()),
            index=2,  # Blue-chip ($1M+)
        )
    with c2:
        status_label = st.selectbox("Lot status", ["All states", "Published / Open", "Closed / Results"])
    with c3:
        search_text = st.text_input("Artist or title (optional)", placeholder="e.g., Picasso, Basquiat, Monet")
    with c4:
        limit = st.number_input("Max lots", min_value=5, max_value=60, value=20, step=5)
    art_types = st.multiselect("Fine-art categories", list(ART_TYPES), default=list(ART_TYPES))
    ctrl1, ctrl2, ctrl3 = st.columns([1.1, 1.1, 2.8])
    with ctrl1:
        allow_live = st.toggle("Use live public sources", value=True, key="high_end_live")
    with ctrl2:
        if st.button("Refresh live lots", icon=":material/refresh:", width="stretch", key="high_end_refresh"):
            load_high_end_feed.clear()
            st.rerun()
    with ctrl3:
        st.caption("Live read-only public sources only. No bidding or transactions; verify with specialist departments.")

if not art_types:
    st.warning("Select at least one fine-art category.", icon=":material/info:")
    st.stop()

status_key = {"All states": "all", "Published / Open": "active", "Closed / Results": "closed"}[status_label]
feed = load_high_end_feed(
    tier=tier_labels[tier_label],
    status=status_key,
    search=search_text.strip(),
    art_types=list(art_types),
    limit=int(limit),
    offline=not allow_live,
)
lots = [lot for lot in (feed.get("lots") or []) if isinstance(lot, dict)]

if not lots:
    st.info("No high-end auction lots matched this query right now. Named gaps are listed below.", icon=":material/search_off:")
    for gap in feed.get("coverage_gaps") or []:
        st.markdown(f"- {gap}")
    st.stop()

top_high = max((float(l.get("estimate_high_usd") or 0) for l in lots), default=0.0)
blue_chip_count = sum(1 for l in lots if float(l.get("estimate_high_usd") or 0) >= 1_000_000)
visible_sold = sum(1 for l in lots if l.get("result_status") == "ResultVisible" and l.get("realized_price_usd"))
with st.container(horizontal=True):
    st.metric("Matching lots in index", f"{int(feed.get('total_available') or 0):,}", border=True)
    st.metric("Shown here", len(lots), border=True)
    st.metric("Highest est. (USD)", usd(top_high), border=True)
    st.metric("Blue-chip ($1M+)", blue_chip_count, border=True)
    st.metric("Visible realized", visible_sold, border=True)
    st.metric("ECB FX date", feed.get("fx_date") or "USD only", border=True)

save_col, save_note = st.columns([1.3, 3], vertical_alignment="center")
with save_col:
    if st.button("Save lots to ledger", icon=":material/bookmark_add:", width="stretch", key="high_end_save"):
        ledger_items = []
        for raw in lots:
            try:
                known = set(HighEndLot.__dataclass_fields__)
                ledger_items.append(HighEndLot(**{k: v for k, v in raw.items() if k in known}).to_ledger_item())
            except TypeError:
                continue
        cfg = load_config().ensure()
        db = Database(cfg.db_path)
        try:
            saved = record_feed(db, {"listings": ledger_items})
        finally:
            db.close()
        load_ledger_observations.clear()
        st.success(f"Saved {saved} high-end lot observation(s) to the opportunity ledger.")
with save_note:
    st.caption(f"Snapshot retrieved {short_text(human_time(feed.get('retrieved_at')), 19)} · nominal and USD values preserved separately.")

st.subheader("High-end auction lots", anchor=False, icon=":material/diamond:")
md = "| Tier | Artist | Title | Type | Estimate (USD) | Realized / Status | Sale / Location | Score |\n"
md += "|---|---|---|---|---|---|---|---|\n"
for lot in lots:
    est_usd = f"{usd(lot.get('estimate_low_usd'))} – {usd(lot.get('estimate_high_usd'))}"
    if lot.get("realized_price_usd"):
        res_text = usd(lot.get("realized_price_usd"))
    elif lot.get("result_status") == "ResultVisible":
        res_text = "ResultVisible"
    else:
        res_text = str(lot.get("result_status") or "unpublished")
    sale = short_text(f"{lot.get('auction_name', '')} ({lot.get('auction_location', '')})", 34)
    title_val = str(lot.get("title", "")) if lot.get("title") else ""
    title_url = str(lot.get("source_url") or "") if lot.get("source_url") else ""
    title_md = f"[{title_val}]({title_url})" if title_url else title_val
    md += (
            f"| {lot.get('tier_label', '')} | {short_text(lot.get('artist'), 26)} | "
            f"{title_md} | {lot.get('art_type', '')} | "
            f"{est_usd} | {res_text} | {sale} | {float(lot.get('evidence_score') or 0):.1f} |\n"
        )
st.markdown(md)

for idx, lot in enumerate(lots):
    label = (
        f"{lot.get('tier_label')} · {lot.get('artist')} — {short_text(lot.get('title'), 46)} "
        f"· {usd(lot.get('estimate_low_usd'))}–{usd(lot.get('estimate_high_usd'))}"
    )
    with st.expander(label, expanded=(idx == 0)):
        c_left, c_right = st.columns([1.4, 1])
        with c_left:
            st.markdown(f"**Nominal estimate:** {_fmt_nominal(lot.get('estimate_low_nominal'), lot.get('estimate_high_nominal'), str(lot.get('currency') or 'USD'))}")
            title_val = str(lot.get("title", "")) if lot.get("title") else ""
            title_url = str(lot.get("source_url") or "") if lot.get("source_url") else ""
            title_display = f"[{title_val}]({title_url})" if title_url else title_val
            st.markdown(title_display)
            st.markdown(f"**USD estimate (ECB {feed.get('fx_date') or 'direct'}):** {usd(lot.get('estimate_low_usd'))} – {usd(lot.get('estimate_high_usd'))}")
            if lot.get("realized_price_usd"):
                st.success(f"Visible realized price (incl. buyer's premium): {usd(lot.get('realized_price_usd'))}")
            elif lot.get("result_status") == "ResultVisible":
                st.caption(f"ResultVisible")
            else:
                st.caption(f"Sale result status: `{lot.get('result_status')}`")
            st.markdown(f"**Where:** {lot.get('where_to_purchase')}")
            st.caption(lot.get("when_to_purchase") or "")
            url = str(lot.get("source_url") or "")
            if url.startswith(("http://", "https://")):
                st.link_button("Open official lot page", url, icon=":material/open_in_new:", type="primary")
        with c_right:
            st.metric("Evidence score (price-neutral)", f"{float(lot.get('evidence_score') or 0):.1f}/100", border=True)
            st.caption(f"Department: {lot.get('department') or 'Unrecorded'} · State: {lot.get('lot_state') or 'unknown'}")
            auth = lot.get("authority") or {}
            if auth.get("url"):
                st.markdown(f"Wikidata: [{auth.get('qid') or 'entity'}]({auth['url']}) — {short_text(auth.get('description'), 90)}")
            for key_name, pts in (lot.get("score_breakdown") or {}).items():
                st.caption(f"- {key_name}: {pts:g}")

        st.markdown("**Due-diligence checklist**")
        for step in lot.get("how_to_purchase") or []:
            st.markdown(f"- {step}")
        st.markdown("**Evidence & named gaps**")
        for ev in lot.get("evidence") or []:
            ev_url = str(ev.get("source_url") or "")
            if ev_url.startswith(("http://", "https://")):
                st.markdown(f"- [{ev.get('claim')}]({ev_url}) · retrieved {ev.get('retrieved_at')}")
        for gap in lot.get("coverage_gaps") or []:
            st.caption(f"Gap: {gap}")

with st.expander("Sources, method, and coverage gaps", icon=":material/info:"):
    st.caption(feed.get("method") or "")
    for src in feed.get("sources") or []:
        st.markdown(f"- **{src.get('name')}** ({src.get('status')}) — {src.get('role')}")
    for gap in feed.get("coverage_gaps") or []:
        st.markdown(f"- {gap}")
