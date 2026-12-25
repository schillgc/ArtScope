"""Build shareable Markdown, HTML, and JSON market-intelligence digests."""

from __future__ import annotations

import html
import json
from typing import Any

from artscope.db import Database
from artscope.evidence import utc_now
from artscope.ledger import diff_observations, summarize_ledger
from artscope.watchlist import scan_alerts


def build_digest(db: Database, limit: int = 1000) -> dict[str, Any]:
    """Assemble a point-in-time digest from real ledger rows and watchlist rules."""
    observations = db.list_ledger_observations(limit=limit)
    return {
        "generated_at": utc_now(),
        "summary": summarize_ledger(observations),
        "changes": diff_observations(observations),
        "alerts": scan_alerts(db, limit=limit)["alerts"],
        "disclaimer": (
            "Research and education only — not financial advice. "
            "Every price and alert reflects recorded observations only."
        ),
    }


def render_digest_markdown(digest: dict[str, Any]) -> str:
    summary = digest.get("summary") or {}
    changes = digest.get("changes") or []
    alerts = digest.get("alerts") or []

    lines = [
        "# ArtScope Market Intelligence Digest",
        "",
        f"Generated: `{digest.get('generated_at', '')}`",
        "",
        "## Ledger summary",
        f"- **Stored observations:** {summary.get('total_observations', 0)}",
        f"- **Unique opportunities:** {summary.get('unique_opportunities', 0)}",
        f"- **Detected changes:** {summary.get('detected_changes', 0)}",
        f"- **Price drops:** {summary.get('price_drops', 0)}",
        f"- **Price increases:** {summary.get('price_increases', 0)}",
        "",
        f"## Watchlist alerts ({len(alerts)})",
    ]
    if not alerts:
        lines.append("_No active watchlist alerts._")
    for alert in alerts:
        url = str(alert.get("source_url") or "")
        link = f" — <{url}>" if url else ""
        lines.append(
            f"- **[{alert.get('kind', 'alert')}] {alert.get('artist', '')} — "
            f"{alert.get('title', '')}**: {alert.get('detail', '')}{link}"
        )

    lines.extend(["", f"## Observed changes ({len(changes)})"])
    if not changes:
        lines.append("_No observation-over-observation changes detected yet._")
    for item in changes[:25]:
        delta = item.get("asking_delta_usd")
        pct = item.get("asking_delta_pct")
        if delta is not None and pct is not None:
            move = f"ask delta {delta:+,.0f} USD ({pct:+.2f}%)"
        else:
            move = "non-price field change"
        lines.append(
            f"- **{item.get('artist', '')} — {item.get('title', '')}** "
            f"({item.get('previous_observed_at', '')} -> {item.get('observed_at', '')}): {move}"
        )

    lines.extend(["", "---", f"_{digest.get('disclaimer', '')}_"])
    return "\n".join(lines)


def _esc(value: object) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def render_digest_html(digest: dict[str, Any]) -> str:
    summary = digest.get("summary") or {}
    changes = digest.get("changes") or []
    alerts = digest.get("alerts") or []

    alert_items = "".join(
        f"<li><strong>[{_esc(a.get('kind'))}] {_esc(a.get('artist'))} &mdash; "
        f"{_esc(a.get('title'))}</strong>: {_esc(a.get('detail'))}"
        + (
            f" &middot; <a href='{_esc(a.get('source_url'))}' rel='noopener noreferrer'>source</a>"
            if str(a.get("source_url") or "").startswith(("http://", "https://"))
            else ""
        )
        + "</li>"
        for a in alerts
    )
    change_items = "".join(
        f"<tr><td>{_esc(c.get('artist'))} &mdash; {_esc(c.get('title'))}</td>"
        f"<td>{_esc(c.get('previous_observed_at'))} &rarr; {_esc(c.get('observed_at'))}</td>"
        f"<td>{_esc(c.get('asking_delta_usd'))} ({_esc(c.get('asking_delta_pct'))}%)</td>"
        f"<td>{_esc(', '.join(c.get('new_anomaly_flags') or []) or 'none')}</td></tr>"
        for c in changes[:25]
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ArtScope Market Intelligence Digest</title>
<style>
  :root {{ --bg:#faf7f2; --card:#fffdf9; --ink:#1f1a17; --muted:#6b5f55; --accent:#b45309; --border:#dfd4c6; }}
  @media (prefers-color-scheme: dark) {{ :root {{ --bg:#12100e; --card:#1d1916; --ink:#f5efe7; --muted:#b8ab9e; --accent:#f59e0b; --border:#3a332d; }} }}
  body {{ margin:0; padding:2rem 1rem 4rem; background:var(--bg); color:var(--ink); font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; line-height:1.55; }}
  main {{ max-width:960px; margin:0 auto; }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:1.2rem 1.4rem; margin-bottom:1.2rem; }}
  .metrics {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr)); gap:.7rem; }}
  .metrics > div {{ border:1px solid var(--border); border-radius:8px; padding:.7rem .9rem; }}
  .metrics span {{ display:block; color:var(--muted); font-size:.8rem; }}
  .metrics strong {{ font-size:1.3rem; }}
  table {{ width:100%; border-collapse:collapse; font-size:.9rem; }}
  th, td {{ text-align:left; padding:.45rem .6rem; border-bottom:1px solid var(--border); }}
  a {{ color:var(--accent); }}
  .muted {{ color:var(--muted); }}
</style>
</head>
<body><main>
<h1>ArtScope Market Intelligence Digest</h1>
<p class="muted">Generated {_esc(digest.get('generated_at'))}</p>
<section class="card metrics">
  <div><span>Observations</span><strong>{summary.get('total_observations', 0)}</strong></div>
  <div><span>Unique works</span><strong>{summary.get('unique_opportunities', 0)}</strong></div>
  <div><span>Detected changes</span><strong>{summary.get('detected_changes', 0)}</strong></div>
  <div><span>Price drops</span><strong>{summary.get('price_drops', 0)}</strong></div>
  <div><span>Active alerts</span><strong>{len(alerts)}</strong></div>
</section>
<section class="card">
  <h2>Watchlist alerts ({len(alerts)})</h2>
  {f"<ul>{alert_items}</ul>" if alert_items else "<p class='muted'>No active watchlist alerts.</p>"}
</section>
<section class="card">
  <h2>Observed changes ({len(changes)})</h2>
  {f"<table><thead><tr><th>Work</th><th>Window</th><th>Ask delta</th><th>New flags</th></tr></thead><tbody>{change_items}</tbody></table>" if change_items else "<p class='muted'>No observation-over-observation changes detected yet.</p>"}
</section>
<p class="muted">{_esc(digest.get('disclaimer'))}</p>
</main></body>
</html>
"""


def render_digest_json(digest: dict[str, Any]) -> str:
    return json.dumps(digest, indent=2, ensure_ascii=False, default=str)
