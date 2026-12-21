from __future__ import annotations

from artscope.models import Brief


def render_markdown(brief: Brief) -> str:
    lines: list[str] = []
    lines.append(f"# ArtScope Brief — run `{brief.run_id}`")
    lines.append("")
    lines.append(f"Generated: `{brief.generated_at}`")
    lines.append("")

    if brief.query.get("artist"):
        lines.append(f"**Query:** artist = `{brief.query['artist']}`")
        lines.append("")

    for sig in brief.signals:
        lines.append("## Signal")
        lines.append(f"- **Type:** `{sig.signal_type}`")
        lines.append(f"- **Confidence:** `{sig.confidence}`")
        lines.append("")
        lines.append("## Valuation")
        v = sig.valuation
        if v.point_usd is not None:
            lines.append(f"- **Point (real 2026 USD):** ${v.point_usd:,.0f}")
            if v.low_usd is not None and v.high_usd is not None:
                lines.append(f"- **Range:** ${v.low_usd:,.0f} – ${v.high_usd:,.0f}")
            else:
                lines.append("- **Range:** unavailable")
        else:
            lines.append("- **Point:** unavailable")
        lines.append(f"- **Method:** `{v.method}`")
        lines.append(f"- **Comparables used:** {v.comparables_used}")
        for note in v.notes:
            lines.append(f"- {note}")
        lines.append("")
        lines.append("## Provenance")
        pr = sig.provenance_risk
        lines.append(f"- **Flags:** {', '.join(pr.flags) if pr.flags else 'none'}")
        lines.append(f"- **Coverage gaps:** {', '.join(pr.coverage_gaps) if pr.coverage_gaps else 'none'}")
        lines.append(f"- **Checked databases:** {', '.join(pr.checked_databases)}")
        lines.append("")
        lines.append("## Art history")
        lines.append(sig.art_historical_note or "_No narrative available._")
        lines.append("")
        lines.append("## Evidence")
        for i, ev in enumerate(sig.evidence, 1):
            lines.append(f"{i}. {ev.claim} — <{ev.source_url}> ({ev.access_status}, {ev.retrieved_at})")
        lines.append("")
        lines.append("## What would change this view")
        lines.append("- A provenance flag clearing after a documented transfer.")
        lines.append("- Additional comparables moving confidence up or down.")
        lines.append("- A live source superseding the seed dataset.")
        lines.append("")

    if brief.discoveries:
        lines.append("## Adjacent artists")
        for item in brief.discoveries:
            lines.append(
                f"- **{item.get('artist', 'unknown')}** "
                f"(tier {item.get('tier', '?')}): {item.get('argument', '')}"
            )
        lines.append("")

    radar = brief.acquisition_radar or {}
    candidates = radar.get("candidates") or []
    if candidates:
        lines.append("## Acquisition radar")
        lines.append(
            "_Ranked monitoring profiles from bundled public records and "
            "illustrative synthetic lots. No live listing or asking price is "
            "verified; prices shown are real 2026 USD from synthetic comparables._"
        )
        for candidate in candidates[:10]:
            lines.append(
                f"- **#{candidate.get('rank', '?')} {candidate.get('artist', 'unknown')}** "
                f"({candidate.get('signal_type', 'educational_only')}, "
                f"score {candidate.get('score', 0)}): "
                f"{candidate.get('target_profile', '')}"
            )
            lines.append(f"  - Why: {candidate.get('why', '')}")
            lines.append(f"  - Where: {'; '.join(candidate.get('where') or [])}")
            lines.append(f"  - When: {candidate.get('when', '')}")
            lines.append(f"  - How: {candidate.get('how', '')}")
            point = candidate.get("budget_point_usd")
            basis = candidate.get("price_basis", "unavailable")
            lines.append(
                f"  - Illustrative budget point: "
                f"${point:,.0f}" if point else
                "  - Illustrative budget point: unavailable"
            )
            lines.append(f"  - Price basis: `{basis}`")
            for gap in (candidate.get("coverage_gaps") or [])[:4]:
                lines.append(f"  - Gap: {gap}")
        for gap in (radar.get("coverage_gaps") or [])[:6]:
            lines.append(f"- Radar gap: {gap}")
        lines.append("")

    if brief.coverage_gaps:
        lines.append("## Coverage gaps")
        for gap in brief.coverage_gaps:
            lines.append(f"- {gap}")
        lines.append("")

    lines.append("---")
    lines.append("_Not financial advice. Synthetic seed data is flagged in lot records._")
    return "\n".join(lines)
