"""Local-first private collection and portfolio tracker.

Tracks acquired works, cost basis, insurance values, provenance review status,
and allocation breakdowns. Mark-to-market comparisons use ONLY real stored
ledger observations matching the artist and title; holdings with no matching
observation stay explicitly marked ``unmarked`` rather than receiving an
invented valuation.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from typing import Any

from artscope.db import Database
from artscope.evidence import utc_now
from artscope.normalize import normalize_artist

ALLOWED_PROVENANCE_STATUS = ("unverified", "review_required", "flagged", "documented")

PORTFOLIO_CSV_FIELDS = [
    "holding_key", "artist", "title", "year", "medium", "acquisition_date",
    "acquisition_cost_usd", "insurance_value_usd", "provenance_status",
    "source_url", "notes", "created_at",
]


def make_holding_key(artist: str, title: str) -> str:
    raw = f"{normalize_artist(artist)}|{normalize_artist(title)}"
    return "holding:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _opt_positive(value: Any, name: str) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    num = float(value)
    if num <= 0:
        raise ValueError(f"{name} must be positive")
    return round(num, 2)


def add_holding(
    db: Database,
    artist: str,
    title: str,
    *,
    year: str = "",
    medium: str = "",
    acquisition_date: str = "",
    acquisition_cost_usd: float | None = None,
    insurance_value_usd: float | None = None,
    provenance_status: str = "unverified",
    source_url: str = "",
    notes: str = "",
) -> dict[str, Any]:
    clean_artist = (artist or "").strip()
    clean_title = (title or "").strip()
    if not clean_artist or not clean_title:
        raise ValueError("artist and title are required")
    status = (provenance_status or "unverified").strip().lower()
    if status not in ALLOWED_PROVENANCE_STATUS:
        raise ValueError(f"provenance_status must be one of {ALLOWED_PROVENANCE_STATUS}")
    holding = {
        "holding_key": make_holding_key(clean_artist, clean_title),
        "artist": clean_artist,
        "title": clean_title,
        "year": str(year or "").strip(),
        "medium": str(medium or "").strip(),
        "acquisition_date": str(acquisition_date or "").strip(),
        "acquisition_cost_usd": _opt_positive(acquisition_cost_usd, "acquisition_cost_usd"),
        "insurance_value_usd": _opt_positive(insurance_value_usd, "insurance_value_usd"),
        "provenance_status": status,
        "source_url": str(source_url or "").strip(),
        "notes": str(notes or "").strip(),
        "created_at": utc_now(),
    }
    db.upsert_holding(holding)
    return holding


def remove_holding(db: Database, holding_key: str) -> bool:
    return db.remove_holding((holding_key or "").strip())


def _latest_ledger_marks(db: Database, limit: int = 1000) -> dict[tuple[str, str], dict[str, Any]]:
    marks: dict[tuple[str, str], dict[str, Any]] = {}
    for row in db.list_ledger_observations(limit=limit):
        key = (normalize_artist(str(row.get("artist") or "")), normalize_artist(str(row.get("title") or "")))
        if key in marks:
            continue
        low = row.get("estimate_low_usd")
        high = row.get("estimate_high_usd")
        mid: float | None = None
        if low is not None and high is not None:
            mid = (float(low) + float(high)) / 2.0
        elif row.get("asking_price_usd") is not None:
            mid = float(row["asking_price_usd"])
        if mid is not None and mid > 0:
            marks[key] = {
                "mark_usd": round(mid, 2),
                "observed_at": str(row.get("observed_at") or ""),
                "source_url": str(row.get("source_url") or ""),
                "basis": str(row.get("estimate_basis") or "ledger observation"),
            }
    return marks


def summarize_portfolio(db: Database, ledger_limit: int = 1000) -> dict[str, Any]:
    holdings = db.list_holdings()
    marks = _latest_ledger_marks(db, limit=ledger_limit)

    total_cost = 0.0
    total_insurance = 0.0
    by_artist: dict[str, float] = {}
    by_medium: dict[str, float] = {}
    by_provenance: dict[str, int] = {}

    marked_count = 0
    marked_cost = 0.0
    marked_value = 0.0
    enriched: list[dict[str, Any]] = []

    for item in holdings:
        cost = float(item["acquisition_cost_usd"]) if item.get("acquisition_cost_usd") is not None else None
        ins = float(item["insurance_value_usd"]) if item.get("insurance_value_usd") is not None else None
        if cost is not None:
            total_cost += cost
            by_artist[item["artist"]] = by_artist.get(item["artist"], 0.0) + cost
            medium_label = item.get("medium") or "Unspecified"
            by_medium[medium_label] = by_medium.get(medium_label, 0.0) + cost
        if ins is not None:
            total_insurance += ins
        p_status = str(item.get("provenance_status") or "unverified")
        by_provenance[p_status] = by_provenance.get(p_status, 0) + 1

        mark = marks.get((normalize_artist(item["artist"]), normalize_artist(item["title"])))
        unrealized: float | None = None
        if mark is not None:
            marked_count += 1
            marked_value += mark["mark_usd"]
            if cost is not None:
                marked_cost += cost
                unrealized = round(mark["mark_usd"] - cost, 2)
        enriched.append({
            **item,
            "latest_mark": mark,
            "unrealized_delta_usd": unrealized,
        })

    return {
        "holding_count": len(holdings),
        "total_acquisition_cost_usd": round(total_cost, 2),
        "total_insurance_value_usd": round(total_insurance, 2),
        "marked_count": marked_count,
        "unmarked_count": len(holdings) - marked_count,
        "marked_cost_basis_usd": round(marked_cost, 2),
        "marked_market_value_usd": round(marked_value, 2),
        "unrealized_delta_usd": round(marked_value - marked_cost, 2) if marked_count and marked_cost else None,
        "allocation_by_artist_usd": dict(sorted(by_artist.items(), key=lambda kv: -kv[1])),
        "allocation_by_medium_usd": dict(sorted(by_medium.items(), key=lambda kv: -kv[1])),
        "provenance_status_counts": dict(sorted(by_provenance.items())),
        "holdings": enriched,
        "note": (
            "Unmarked holdings have no matching observation in the local opportunity ledger; "
            "no synthetic mark-to-market price is ever fabricated."
        ),
    }


def export_portfolio_csv(holdings: list[dict[str, Any]]) -> str:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=PORTFOLIO_CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for row in holdings:
        writer.writerow(row)
    return output.getvalue()


def export_portfolio_json(holdings: list[dict[str, Any]]) -> str:
    return json.dumps(holdings, indent=2, ensure_ascii=False, default=str)
