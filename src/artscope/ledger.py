"""Rolling, evidence-linked snapshots of publicly visible opportunities."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from artscope.db import Database
from artscope.evidence import utc_now
from artscope.normalize import normalize_artist


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result > 0 else None


def _key(item: dict[str, Any]) -> str:
    source_id = str(item.get("id") or "").strip()
    if source_id:
        return source_id
    raw = "|".join((normalize_artist(str(item.get("artist") or "")),
                    str(item.get("title") or "").casefold()))
    return "opportunity:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def make_observation(item: dict[str, Any], observed_at: str | None = None) -> dict[str, Any]:
    """Normalize a listing into a timestamped ledger observation."""
    benchmark = item.get("benchmark") if isinstance(item.get("benchmark"), dict) else {}
    evidence = [dict(record) for record in item.get("evidence", [])
                if isinstance(record, dict) and record.get("source_url")
                and record.get("retrieved_at")]
    listing_url = str(item.get("source_url") or "")
    listing_retrieved = str(item.get("retrieved_at") or observed_at or utc_now())
    if listing_url:
        evidence.insert(0, {
            "claim": "Published live asking price and listing details",
            "source_url": listing_url,
            "retrieved_at": listing_retrieved,
        })
    for url in benchmark.get("source_urls") or []:
        if url:
            evidence.append({
                "claim": "Comparable auction record used by the listing benchmark",
                "source_url": str(url),
                "retrieved_at": str(benchmark.get("retrieved_at") or listing_retrieved),
            })
    unique_evidence = list({(e["source_url"], e["retrieved_at"]): e for e in evidence}.values())

    estimate_low = _number(benchmark.get("median_estimate_low_usd"))
    estimate_high = _number(benchmark.get("median_estimate_high_usd"))
    if estimate_low is None and estimate_high is None:
        midpoint = _number(benchmark.get("median_estimate_usd"))
        estimate_low = estimate_high = midpoint

    realized_count = int(benchmark.get("lot_count") or 0)
    estimate_count = int(benchmark.get("estimate_count") or 0)
    hidden_count = int(benchmark.get("hidden_result_count") or 0)
    liquidity = {
        "indicator": (
            "stronger evidence" if realized_count >= 3 else
            "limited evidence" if realized_count or estimate_count else "unknown"
        ),
        "basis": "count of recent visible same-artist comparable records; not a resale guarantee",
        "visible_realized_count": realized_count,
        "estimate_only_count": estimate_count,
        "hidden_result_count": hidden_count,
        "available_quantity": int(item.get("available_quantity") or 0),
    }

    flags: list[str] = []
    ask = _number(item.get("asking_price_usd"))
    if ask and estimate_low and estimate_high:
        midpoint = (estimate_low + estimate_high) / 2
        if midpoint and abs(ask - midpoint) / midpoint > 0.40:
            flags.append("asking_price_differs_from_comparable_estimate_midpoint_over_40pct")
    provenance = item.get("provenance_risk")
    if isinstance(provenance, dict):
        flags.extend(str(flag) for flag in provenance.get("flags", []) if flag)
    status = str(item.get("sale_status") or "").casefold().replace(" ", "_")
    if status == "passed_in":
        flags.append("passed_in")

    return {
        "opportunity_key": _key(item),
        "observed_at": observed_at or utc_now(),
        "artist": str(item.get("artist") or "Unknown artist"),
        "title": str(item.get("title") or "Untitled"),
        "asking_price_usd": ask,
        "estimate_low_usd": estimate_low,
        "estimate_high_usd": estimate_high,
        "estimate_basis": str(benchmark.get("benchmark_kind") or "unavailable"),
        "liquidity": liquidity,
        "anomaly_flags": sorted(set(flags)),
        "evidence": unique_evidence,
        "source_url": listing_url,
        "sale_status": status,
        "payload": item,
    }


def record_feed(db: Database, feed: dict[str, Any], observed_at: str | None = None) -> int:
    """Append observations for all listings in one live feed snapshot."""
    count = 0
    for item in feed.get("listings", []):
        if not isinstance(item, dict):
            continue
        observation = make_observation(item, observed_at=observed_at)
        if observation["sale_status"] == "passed_in":
            earlier = db.list_ledger_observations(observation["opportunity_key"], limit=1000)
            prior_passes = sum(row.get("sale_status") == "passed_in" for row in earlier)
            if prior_passes:
                observation["anomaly_flags"].append("repeated_passed_in_lot")
        db.add_ledger_observation(observation)
        count += 1
    return count


def export_json(observations: list[dict[str, Any]]) -> str:
    return json.dumps(observations, indent=2, ensure_ascii=False, default=str)
