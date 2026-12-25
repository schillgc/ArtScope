from __future__ import annotations

import html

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
        if pr.chain:
            lines.append("")
            lines.append("### Custody chain")
            lines.append("| Year | Event | Party | Documented | Synthetic | Source |")
            lines.append("|---|---|---|---|---|---|")
            for event in pr.chain:
                year = event.get("year") or "unrecorded"
                kind = str(event.get("event") or "").replace("|", "\\|")
                party = str(event.get("party") or "").replace("|", "\\|")
                doc = "yes" if event.get("documented") else "no (review)"
                syn = "yes" if event.get("synthetic") else "no"
                src = str(event.get("source_url") or "")
                lines.append(f"| {year} | {kind} | {party} | {doc} | {syn} | {src} |")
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


def _esc(value: object) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def render_html(brief: Brief) -> str:
    """Render a self-contained, escaped editorial HTML research brief."""
    sections: list[str] = [
        f"<header><p class='eyebrow'>ArtScope Research Brief</p>"
        f"<h1>Run <code>{_esc(brief.run_id)}</code></h1>"
        f"<p class='meta'>Generated {_esc(brief.generated_at)}"
        + (f" &middot; Query: <strong>{_esc(brief.query.get('artist'))}</strong>" if brief.query.get("artist") else "")
        + "</p></header>"
    ]

    for sig in brief.signals:
        v = sig.valuation
        pr = sig.provenance_risk
        point_html = (
            f"${v.point_usd:,.0f}" if v.point_usd is not None else "Unavailable"
        )
        range_html = (
            f"${v.low_usd:,.0f} &ndash; ${v.high_usd:,.0f}"
            if v.low_usd is not None and v.high_usd is not None
            else "Unavailable"
        )
        notes_html = "".join(f"<li>{_esc(n)}</li>" for n in v.notes)
        flags_html = (
            "".join(f"<span class='pill warn'>{_esc(f)}</span>" for f in pr.flags)
            if pr.flags
            else "<span class='pill ok'>No risk-window flags recorded</span>"
        )
        chain_rows = "".join(
            f"<tr><td>{_esc(e.get('year') or 'unrecorded')}</td>"
            f"<td>{_esc(e.get('event'))}</td>"
            f"<td>{_esc(e.get('party'))}</td>"
            f"<td>{'yes' if e.get('documented') else 'no (review)'}</td>"
            f"<td>{'yes' if e.get('synthetic') else 'no'}</td></tr>"
            for e in pr.chain
        )
        chain_html = (
            f"<table><thead><tr><th>Year</th><th>Event</th><th>Party</th>"
            f"<th>Documented</th><th>Synthetic</th></tr></thead>"
            f"<tbody>{chain_rows}</tbody></table>"
            if chain_rows
            else "<p class='muted'>No custody events recorded.</p>"
        )
        evidence_items = []
        for ev in sig.evidence:
            url = str(ev.source_url or "")
            if url.startswith(("http://", "https://")):
                link = f"<a href='{_esc(url)}' rel='noopener noreferrer'>{_esc(url)}</a>"
            else:
                link = f"<code>{_esc(url)}</code>"
            evidence_items.append(
                f"<li>{_esc(ev.claim)} &mdash; {link} "
                f"<span class='muted'>({_esc(ev.access_status)}, {_esc(ev.retrieved_at)})</span></li>"
            )
        sections.append(
            f"<section class='card'>"
            f"<div class='badges'><span class='pill'>{_esc(sig.signal_type)}</span>"
            f"<span class='pill'>confidence: {_esc(sig.confidence)}</span>"
            f"<span class='pill'>method: {_esc(v.method)}</span></div>"
            f"<h2>Valuation (Real 2026 USD)</h2>"
            f"<div class='metrics'>"
            f"<div><span>Point estimate</span><strong>{point_html}</strong></div>"
            f"<div><span>Range</span><strong>{range_html}</strong></div>"
            f"<div><span>Comparables used</span><strong>{v.comparables_used}</strong></div>"
            f"</div>"
            + (f"<ul>{notes_html}</ul>" if notes_html else "")
            + f"<h2>Provenance</h2>"
            f"<p>{flags_html}</p>"
            f"<p class='meta'>Checked databases: {_esc(', '.join(pr.checked_databases) or 'none')}</p>"
            f"{chain_html}"
            f"<h2>Art history</h2>"
            f"<p class='narrative'>{_esc(sig.art_historical_note)}</p>"
            f"<h2>Evidence trail</h2>"
            + (f"<ol>{''.join(evidence_items)}</ol>" if evidence_items else "<p class='muted'>No evidence items recorded.</p>")
            + "</section>"
        )

    if brief.discoveries:
        items = "".join(
            f"<li><strong>{_esc(d.get('artist', 'unknown'))}</strong> "
            f"(tier {_esc(d.get('tier', '?'))}): {_esc(d.get('argument', ''))}</li>"
            for d in brief.discoveries
        )
        sections.append(f"<section class='card'><h2>Adjacent artists</h2><ul>{items}</ul></section>")

    if brief.coverage_gaps:
        gaps = "".join(f"<li>{_esc(g)}</li>" for g in brief.coverage_gaps)
        sections.append(f"<section class='card'><h2>Coverage gaps</h2><ul>{gaps}</ul></section>")

    body = "\n".join(sections)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ArtScope Brief — {_esc(brief.run_id)}</title>
<style>
  :root {{ --bg:#faf7f2; --card:#fffdf9; --ink:#1f1a17; --muted:#6b5f55; --accent:#b45309; --border:#dfd4c6; --warn-bg:#fef3c7; --warn-ink:#92400e; --ok-bg:#ecfdf5; --ok-ink:#065f46; }}
  @media (prefers-color-scheme: dark) {{ :root {{ --bg:#12100e; --card:#1d1916; --ink:#f5efe7; --muted:#b8ab9e; --accent:#f59e0b; --border:#3a332d; --warn-bg:#3b2608; --warn-ink:#fcd34d; --ok-bg:#064e3b; --ok-ink:#a7f3d0; }} }}
  body {{ margin:0; padding:2rem 1rem 4rem; background:var(--bg); color:var(--ink); font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; line-height:1.55; }}
  main {{ max-width:960px; margin:0 auto; }}
  header {{ margin-bottom:1.5rem; padding-bottom:1rem; border-bottom:1px solid var(--border); }}
  .eyebrow {{ text-transform:uppercase; letter-spacing:.08em; font-size:.75rem; color:var(--accent); font-weight:700; margin:0 0 .25rem; }}
  h1 {{ margin:.1rem 0 .4rem; font-size:2rem; }}
  h2 {{ margin:1.4rem 0 .6rem; font-size:1.15rem; border-bottom:1px solid var(--border); padding-bottom:.25rem; }}
  .meta, .muted {{ color:var(--muted); font-size:.9rem; }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:1.25rem 1.5rem; margin-bottom:1.25rem; }}
  .metrics {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:.75rem; margin:.75rem 0; }}
  .metrics > div {{ border:1px solid var(--border); border-radius:8px; padding:.75rem 1rem; }}
  .metrics span {{ display:block; font-size:.8rem; color:var(--muted); }}
  .metrics strong {{ font-size:1.25rem; }}
  .badges {{ display:flex; flex-wrap:wrap; gap:.4rem; margin-bottom:.5rem; }}
  .pill {{ display:inline-block; padding:.2rem .6rem; border-radius:999px; font-size:.8rem; border:1px solid var(--border); margin-right:.35rem; }}
  .pill.warn {{ background:var(--warn-bg); color:var(--warn-ink); border-color:transparent; }}
  .pill.ok {{ background:var(--ok-bg); color:var(--ok-ink); border-color:transparent; }}
  table {{ width:100%; border-collapse:collapse; font-size:.9rem; margin-top:.5rem; }}
  th, td {{ text-align:left; padding:.45rem .6rem; border-bottom:1px solid var(--border); vertical-align:top; }}
  .narrative {{ white-space:pre-line; }}
  footer {{ text-align:center; color:var(--muted); font-size:.85rem; margin-top:2rem; }}
  a {{ color:var(--accent); }}
</style>
</head>
<body><main>
{body}
<footer>Research and education only &mdash; not financial advice. Synthetic seed records are labeled.</footer>
</main></body>
</html>
"""
