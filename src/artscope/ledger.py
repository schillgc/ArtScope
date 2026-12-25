"""Rolling, evidence-linked snapshots of publicly visible opportunities."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from typing import Any

from artscope.db import Database
from artscope.evidence import utc_now
from artscope.normalize import normalize_artist

LEDGER_CSV_FIELDS = [
    "opportunity_key", "observed_at", "artist", "title", "asking_price_usd",
    "estimate_low_usd", "estimate_high_usd", "estimate_basis", "liquidity_indicator",
    "visible_realized_count", "estimate_only_count", "hidden_result_count",
    "available_quantity", "anomaly_flags", "evidence", "source_url",
]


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


def export_csv(observations: list[dict[str, Any]]) -> str:
    """Serialize ledger observations as a flat, audit-friendly CSV."""
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=LEDGER_CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for row in observations:
        liquidity = row.get("liquidity") if isinstance(row.get("liquidity"), dict) else {}
        writer.writerow({
            "opportunity_key": row.get("opportunity_key", ""),
            "observed_at": row.get("observed_at", ""),
            "artist": row.get("artist", ""),
            "title": row.get("title", ""),
            "asking_price_usd": row.get("asking_price_usd"),
            "estimate_low_usd": row.get("estimate_low_usd"),
            "estimate_high_usd": row.get("estimate_high_usd"),
            "estimate_basis": row.get("estimate_basis", ""),
            "liquidity_indicator": liquidity.get("indicator", ""),
            "visible_realized_count": liquidity.get("visible_realized_count", ""),
            "estimate_only_count": liquidity.get("estimate_only_count", ""),
            "hidden_result_count": liquidity.get("hidden_result_count", ""),
            "available_quantity": liquidity.get("available_quantity", ""),
            "anomaly_flags": json.dumps(row.get("anomaly_flags") or [], ensure_ascii=False),
            "evidence": json.dumps(row.get("evidence") or [], ensure_ascii=False),
            "source_url": row.get("source_url", ""),
        })
    return output.getvalue()


def _estimate_midpoint(row: dict[str, Any]) -> float | None:
    low = _number(row.get("estimate_low_usd"))
    high = _number(row.get("estimate_high_usd"))
    if low is not None and high is not None:
        return (low + high) / 2.0
    return low if low is not None else high


def diff_observations(observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compute consecutive observation deltas per opportunity key.

    Only compares real stored observations sharing an ``opportunity_key``.
    Missing prices or estimate bounds produce ``None`` deltas rather than
    imputed values. Results are ordered newest-first.
    """
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in observations:
        if not isinstance(row, dict):
            continue
        key = str(row.get("opportunity_key") or "").strip()
        if not key:
            continue
        grouped.setdefault(key, []).append(row)

    changes: list[dict[str, Any]] = []
    for key, rows in grouped.items():
        if len(rows) < 2:
            continue
        ordered = sorted(rows, key=lambda item: str(item.get("observed_at") or ""))
        for prev, curr in zip(ordered, ordered[1:]):
            prev_ask = _number(prev.get("asking_price_usd"))
            curr_ask = _number(curr.get("asking_price_usd"))
            ask_delta = (curr_ask - prev_ask) if (prev_ask is not None and curr_ask is not None) else None
            ask_pct = (
                round((ask_delta / prev_ask) * 100.0, 2)
                if (ask_delta is not None and prev_ask)
                else None
            )

            prev_mid = _estimate_midpoint(prev)
            curr_mid = _estimate_midpoint(curr)
            mid_delta = (curr_mid - prev_mid) if (prev_mid is not None and curr_mid is not None) else None
            mid_pct = (
                round((mid_delta / prev_mid) * 100.0, 2)
                if (mid_delta is not None and prev_mid)
                else None
            )

            prev_flags = set(str(f) for f in (prev.get("anomaly_flags") or []) if f)
            curr_flags = set(str(f) for f in (curr.get("anomaly_flags") or []) if f)
            new_flags = sorted(curr_flags - prev_flags)
            cleared_flags = sorted(prev_flags - curr_flags)

            prev_liq = str((prev.get("liquidity") or {}).get("indicator") or "unknown") if isinstance(prev.get("liquidity"), dict) else "unknown"
            curr_liq = str((curr.get("liquidity") or {}).get("indicator") or "unknown") if isinstance(curr.get("liquidity"), dict) else "unknown"
            liquidity_changed = prev_liq != curr_liq

            if (
                ask_delta in (None, 0.0)
                and mid_delta in (None, 0.0)
                and not new_flags
                and not cleared_flags
                and not liquidity_changed
                and prev.get("sale_status") == curr.get("sale_status")
            ):
                continue

            changes.append({
                "opportunity_key": key,
                "artist": str(curr.get("artist") or "Unknown artist"),
                "title": str(curr.get("title") or "Untitled"),
                "previous_observed_at": str(prev.get("observed_at") or ""),
                "observed_at": str(curr.get("observed_at") or ""),
                "previous_asking_price_usd": prev_ask,
                "asking_price_usd": curr_ask,
                "asking_delta_usd": ask_delta,
                "asking_delta_pct": ask_pct,
                "previous_estimate_mid_usd": prev_mid,
                "estimate_mid_usd": curr_mid,
                "estimate_mid_delta_usd": mid_delta,
                "estimate_mid_delta_pct": mid_pct,
                "new_anomaly_flags": new_flags,
                "cleared_anomaly_flags": cleared_flags,
                "previous_liquidity": prev_liq,
                "liquidity": curr_liq,
                "previous_sale_status": str(prev.get("sale_status") or ""),
                "sale_status": str(curr.get("sale_status") or ""),
                "source_url": str(curr.get("source_url") or ""),
            })

    changes.sort(key=lambda item: item["observed_at"], reverse=True)
    return changes


def summarize_ledger(observations: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute aggregate audit statistics over stored ledger observations."""
    unique_keys: set[str] = set()
    flag_counts: dict[str, int] = {}
    liquidity_counts: dict[str, int] = {}
    with_estimate_band = 0
    with_price = 0
    with_evidence = 0

    for row in observations:
        if not isinstance(row, dict):
            continue
        key = str(row.get("opportunity_key") or "").strip()
        if key:
            unique_keys.add(key)
        if _number(row.get("asking_price_usd")) is not None:
            with_price += 1
        if row.get("estimate_low_usd") is not None or row.get("estimate_high_usd") is not None:
            with_estimate_band += 1
        if row.get("evidence"):
            with_evidence += 1
        liq = row.get("liquidity") if isinstance(row.get("liquidity"), dict) else {}
        indicator = str(liq.get("indicator") or "unknown")
        liquidity_counts[indicator] = liquidity_counts.get(indicator, 0) + 1
        for flag in row.get("anomaly_flags") or []:
            if flag:
                name = str(flag)
                flag_counts[name] = flag_counts.get(name, 0) + 1

    changes = diff_observations(observations)
    price_drops = sum(1 for item in changes if (item["asking_delta_usd"] or 0.0) < 0)
    price_increases = sum(1 for item in changes if (item["asking_delta_usd"] or 0.0) > 0)

    return {
        "total_observations": len(observations),
        "unique_opportunities": len(unique_keys),
        "with_asking_price": with_price,
        "with_estimate_band": with_estimate_band,
        "with_evidence": with_evidence,
        "liquidity_breakdown": dict(sorted(liquidity_counts.items())),
        "anomaly_flag_counts": dict(sorted(flag_counts.items())),
        "detected_changes": len(changes),
        "price_drops": price_drops,
        "price_increases": price_increases,
    }
