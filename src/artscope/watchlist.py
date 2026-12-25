"""Persistent artist watchlist and evidence-backed ledger alert scanner."""

from __future__ import annotations

from typing import Any

from artscope.db import Database
from artscope.evidence import utc_now
from artscope.ledger import diff_observations
from artscope.normalize import normalize_artist


def add_watch(
    db: Database,
    artist: str,
    max_price_usd: float | None = None,
    min_drop_pct: float = 10.0,
    note: str = "",
) -> dict[str, Any]:
    clean_artist = (artist or "").strip()
    if not clean_artist:
        raise ValueError("artist name cannot be empty")
    key = normalize_artist(clean_artist)
    if not key:
        raise ValueError("artist name must contain letters or digits")
    max_price = float(max_price_usd) if max_price_usd is not None else None
    if max_price is not None and max_price <= 0:
        raise ValueError("max_price_usd must be positive")
    drop_pct = max(0.0, float(min_drop_pct))
    created_at = utc_now()
    db.upsert_watch(key, clean_artist, max_price, drop_pct, note.strip(), created_at)
    return {
        "artist_key": key,
        "artist": clean_artist,
        "max_price_usd": max_price,
        "min_drop_pct": drop_pct,
        "note": note.strip(),
        "created_at": created_at,
    }


def remove_watch(db: Database, artist: str) -> bool:
    return db.remove_watch(normalize_artist(artist))


def scan_alerts(
    db: Database,
    limit: int = 1000,
) -> dict[str, Any]:
    """Compare stored ledger observations against the watchlist rules.

    Produces alerts strictly from real recorded observations and deltas.
    Never invents prices or triggers on missing values.
    """
    entries = db.list_watchlist()
    observations = db.list_ledger_observations(limit=limit)
    changes = diff_observations(observations)
    by_key = {entry["artist_key"]: entry for entry in entries}

    alerts: list[dict[str, Any]] = []
    # 1. Price-ceiling and anomaly alerts on the newest observation per opportunity
    seen_opportunities: set[str] = set()
    for row in observations:
        opp_key = str(row.get("opportunity_key") or "")
        if not opp_key or opp_key in seen_opportunities:
            continue
        seen_opportunities.add(opp_key)
        artist_key = normalize_artist(str(row.get("artist") or ""))
        rule = by_key.get(artist_key)
        if not rule:
            continue
        ask = row.get("asking_price_usd")
        if rule.get("max_price_usd") is not None and ask is not None:
            try:
                ask_val = float(ask)
            except (TypeError, ValueError):
                ask_val = None
            if ask_val is not None and ask_val <= float(rule["max_price_usd"]):
                alerts.append({
                    "kind": "at_or_below_max_price",
                    "artist": row.get("artist"),
                    "title": row.get("title"),
                    "opportunity_key": opp_key,
                    "observed_at": row.get("observed_at"),
                    "detail": (
                        f"Published ask ${ask_val:,.0f} is at or below watchlist "
                        f"ceiling ${float(rule['max_price_usd']):,.0f}"
                    ),
                    "source_url": row.get("source_url") or "",
                })
        flags = [str(f) for f in (row.get("anomaly_flags") or []) if f]
        if flags:
            alerts.append({
                "kind": "anomaly_flag",
                "artist": row.get("artist"),
                "title": row.get("title"),
                "opportunity_key": opp_key,
                "observed_at": row.get("observed_at"),
                "detail": "Active flag(s): " + ", ".join(flags),
                "source_url": row.get("source_url") or "",
            })

    # 2. Price-drop and newly triggered flag alerts across consecutive observations
    for delta in changes:
        artist_key = normalize_artist(str(delta.get("artist") or ""))
        rule = by_key.get(artist_key)
        if not rule:
            continue
        pct = delta.get("asking_delta_pct")
        threshold = float(rule.get("min_drop_pct") or 0.0)
        if pct is not None and pct <= -threshold and (delta.get("asking_delta_usd") or 0.0) < 0:
            alerts.append({
                "kind": "price_drop",
                "artist": delta.get("artist"),
                "title": delta.get("title"),
                "opportunity_key": delta.get("opportunity_key"),
                "observed_at": delta.get("observed_at"),
                "detail": (
                    f"Ask dropped {delta['asking_delta_usd']:+,.0f} USD ({pct:+.2f}%) "
                    f"from {delta['previous_observed_at']}"
                ),
                "source_url": delta.get("source_url") or "",
            })
        if delta.get("new_anomaly_flags"):
            alerts.append({
                "kind": "new_anomaly_flag",
                "artist": delta.get("artist"),
                "title": delta.get("title"),
                "opportunity_key": delta.get("opportunity_key"),
                "observed_at": delta.get("observed_at"),
                "detail": "New flag(s): " + ", ".join(delta["new_anomaly_flags"]),
                "source_url": delta.get("source_url") or "",
            })

    alerts.sort(key=lambda item: str(item.get("observed_at") or ""), reverse=True)
    return {
        "scanned_at": utc_now(),
        "watchlist_count": len(entries),
        "observations_scanned": len(observations),
        "alerts": alerts,
    }
