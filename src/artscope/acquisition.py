"""Free, offline-first acquisition radar for ArtScope.

This module turns bundled seed records and the bundled open public-data
snapshots into a ranked *monitoring* list. It deliberately does not claim to
know a current asking price, a live listing, or a sale date: no verified free
keyless feed supplies those facts. Every candidate is therefore a target
profile with how/where/when/why guidance, named coverage gaps, and a citation
trail. Synthetic seed lots are always labeled as illustrative.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any

from artscope import public_data
from artscope.agents.base import Agent, AgentContext
from artscope.evidence import utc_now
from artscope.models import Evidence, Lot
from artscope.normalize import cpi_adjust, median, normalize_artist, year_of
from artscope.paths import data_dir

_GLOBAL_GAPS = [
    "This offline radar does not use live inventory; published Buy Now asking "
    "prices with source URLs are shown on the Live value picks page.",
    "No verified free keyless realized-price feed is integrated; all price "
    "figures come from synthetic seed lots and are illustrative only.",
    "No verified current sale date, condition report, or title status is "
    "available for any candidate.",
    "Public snapshots are point-in-time; run `artscope public-data refresh` "
    "to update museum and authority metadata.",
]


@dataclass
class AcquisitionCandidate:
    """A research target profile, not a specific offer to buy."""

    artist: str
    target_profile: str
    movement: str = "Unclassified"
    rank: int = 0
    score: float = 0.0
    signal_type: str = "educational_only"
    confidence: str = "low"
    budget_low_usd: float | None = None
    budget_point_usd: float | None = None
    budget_high_usd: float | None = None
    price_basis: str = "unavailable"
    why: str = ""
    where: list[str] = field(default_factory=list)
    when: str = ""
    how: str = ""
    evidence: list[Evidence] = field(default_factory=list)
    coverage_gaps: list[str] = field(default_factory=list)
    provenance_flags: list[str] = field(default_factory=list)
    checked_databases: list[str] = field(default_factory=list)
    source_record_counts: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["evidence"] = [asdict(item) for item in self.evidence]
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AcquisitionCandidate":
        clean = dict(data)
        clean["evidence"] = [
            Evidence.from_dict(item) for item in (data.get("evidence") or [])
            if isinstance(item, dict)
        ]
        known = set(cls.__dataclass_fields__)
        return cls(**{key: value for key, value in clean.items() if key in known})


@dataclass
class AcquisitionRadar:
    """Ranked candidate list plus the gaps that bound its interpretation."""

    generated_at: str
    query: dict[str, Any]
    candidates: list[AcquisitionCandidate] = field(default_factory=list)
    coverage_gaps: list[str] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)
    snapshot_retrieved_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "query": dict(self.query),
            "candidates": [item.to_dict() for item in self.candidates],
            "coverage_gaps": list(self.coverage_gaps),
            "sources": [dict(source) for source in self.sources],
            "snapshot_retrieved_at": self.snapshot_retrieved_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AcquisitionRadar":
        return cls(
            generated_at=str(data.get("generated_at") or ""),
            query=dict(data.get("query") or {}),
            candidates=[
                AcquisitionCandidate.from_dict(item)
                for item in (data.get("candidates") or [])
                if isinstance(item, dict)
            ],
            coverage_gaps=list(data.get("coverage_gaps") or []),
            sources=[
                dict(item) for item in (data.get("sources") or [])
                if isinstance(item, dict)
            ],
            snapshot_retrieved_at=str(data.get("snapshot_retrieved_at") or ""),
        )


class AcquisitionRadarAgent(Agent):
    """Core agent that attaches a radar to every research run."""

    name = "acquisition_radar"

    def run(self, ctx: AgentContext) -> dict[str, Any]:
        radar = build_radar(
            {
                "artist": ctx.query.get("artist"),
                "budget_usd": ctx.query.get("budget_usd"),
                "limit": ctx.query.get("radar_limit", 10),
            }
        )
        ctx.state["acquisition_radar"] = radar.to_dict()
        ctx.record(self.name, candidates=len(radar.candidates))
        return ctx.state["acquisition_radar"]


def _read_json(path: Any, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError):
        return default


def _seed_artists() -> list[dict[str, Any]]:
    raw = _read_json(data_dir() / "sample_artists.json", [])
    merged: dict[str, dict[str, Any]] = {}
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        key = normalize_artist(name)
        if not name or not key:
            continue
        primary = merged.get(key)
        # A duplicate placeholder has a shorter narrative; keep the richer one.
        if primary is None or len(str(item.get("narrative") or "")) > len(
            str(primary.get("narrative") or "")
        ):
            merged[key] = item
    return list(merged.values())


def _seed_lots() -> list[Lot]:
    raw = _read_json(data_dir() / "sample_lots.json", [])
    return [
        Lot.from_dict(item) for item in (raw if isinstance(raw, list) else [])
        if isinstance(item, dict)
    ]


def _names_for(artist: dict[str, Any]) -> list[str]:
    names = [str(artist.get("name") or "")]
    names.extend(str(item) for item in (artist.get("aliases") or []))
    return [name for name in dict.fromkeys(names) if name]


def _merged_public_records(names: list[str]) -> dict[str, list[dict[str, Any]]]:
    merged: dict[str, list[dict[str, Any]]] = {
        "artworks": [], "objects": [], "entities": []
    }
    seen: dict[str, set[str]] = {key: set() for key in merged}
    for name in names:
        records = public_data.records_for(name)
        for kind, rows in records.items():
            for row in rows:
                marker = str(row.get("source_url") or row.get("record_id") or id(row))
                if marker not in seen[kind]:
                    seen[kind].add(marker)
                    merged[kind].append(row)
    return merged


def _record_count(records: dict[str, list[dict[str, Any]]]) -> int:
    return sum(len(rows) for rows in records.values())


def _budget_from_lots(lots: list[Lot]) -> tuple[float | None, float | None, float | None, str]:
    points: list[float] = []
    lows: list[float] = []
    highs: list[float] = []
    for lot in lots:
        year = year_of(lot.sale_date or lot.year) or 2026
        if lot.hammer is not None:
            points.append(cpi_adjust(float(lot.hammer), year))
        if lot.estimate_low is not None:
            lows.append(cpi_adjust(float(lot.estimate_low), year))
        if lot.estimate_high is not None:
            highs.append(cpi_adjust(float(lot.estimate_high), year))
    if not points and not lows and not highs:
        return None, None, None, "unavailable"
    return (
        median(lows or points),
        median(points or lows or highs),
        median(highs or points or lows),
        "synthetic_seed_lots_illustrative_real_2026_usd",
    )


def _medium_profile(lots: list[Lot], tags: list[str]) -> str:
    if lots:
        counts: dict[str, int] = {}
        for lot in lots:
            medium = str(lot.medium or "").strip().lower()
            if medium:
                counts[medium] = counts.get(medium, 0) + 1
        if counts:
            return max(counts, key=counts.get)
    for tag in tags:
        if tag in {"shaped_canvas", "calligraphy", "surrealism", "abstraction"}:
            return str(tag).replace("_", " ")
    return "work on canvas or paper (to be confirmed)"


def _score(
    artist: dict[str, Any],
    records: dict[str, list[dict[str, Any]]],
    lots: list[Lot],
    budget_usd: float | None,
    point_budget: float | None,
    flags: list[str],
) -> float:
    evidence_points = min(_record_count(records), 8) / 8 * 25
    exhibitions = int(artist.get("exhibitions_count") or 0)
    institution_points = min(exhibitions, 50) / 50 * 20
    tier_points = min(int(artist.get("tier") or 1), 3) / 3 * 15
    narrative = str(artist.get("narrative") or "")
    narrative_points = 10 if len(narrative.split()) >= 150 else 5
    comparable_points = 10 if len(lots) >= 2 else (5 if lots else 0)
    if budget_usd is not None and point_budget is not None:
        budget_points = 20 if point_budget <= budget_usd * 1.25 else 10
    elif budget_usd is not None:
        budget_points = 0
    else:
        budget_points = 10  # neutral when no budget was supplied
    penalty = min(10, 5 * len(flags))
    total = (
        evidence_points + institution_points + tier_points + narrative_points
        + comparable_points + budget_points - penalty
    )
    return round(max(0.0, min(100.0, total)), 1)


def _why(artist: dict[str, Any], records: dict[str, list[dict[str, Any]]], profile: str) -> str:
    name = str(artist.get("name") or "This artist")
    movement = str(artist.get("movement") or "an unclassified movement")
    exhibitions = int(artist.get("exhibitions_count") or 0)
    narrative = " ".join(str(artist.get("narrative") or "").split())
    if len(narrative) > 320:
        narrative = narrative[:317].rsplit(" ", 1)[0] + "…"
    return (
        f"Monitoring case for {name}: associated with {movement}, with "
        f"{exhibitions} seed-recorded exhibitions and {_record_count(records)} "
        f"bundled public authority/collection records. Target profile: {profile}. "
        f"{narrative} This is an art-historical argument for monitoring, not a "
        "prediction of price or liquidity."
    ).strip()


def _where(records: dict[str, list[dict[str, Any]]]) -> list[str]:
    channels = [
        "Auction: read the house's published catalogue page directly; no "
        "keyless live-lot feed is integrated.",
        "Primary/resale: contact representing galleries, the estate, or artist "
        "foundation after confirming current representation.",
        "Dealer platforms: require a condition report, provenance documents, "
        "and written return terms before any deposit.",
    ]
    if _record_count(records):
        channels.append(
            "Museum and authority records are research comparators only — a "
            "collection object is not treated as available for purchase."
        )
    return channels


def _when(lots: list[Lot]) -> str:
    dates = [str(lot.sale_date) for lot in lots if lot.sale_date]
    recent = max(dates) if dates else ""
    tail = (
        f"Most recent bundled synthetic comparable: {recent} (illustrative, "
        "not an offering). " if recent else ""
    )
    return (
        tail + "No verified current sale date is available. Monitor public "
        "auction calendars and gallery releases, then verify the exact lot "
        "page before acting."
    )


def _how() -> str:
    return (
        "Define the target profile and maximum budget first. For any specific "
        "work, request high-resolution images, a condition report, full "
        "ownership history, and export/import guidance. Cross-check public "
        "museum and authority records, check public stolen-art notices, and "
        "treat any custody gap as unresolved until documented. Obtain an "
        "independent expert review before funds move. No purchase is "
        "recommended as a certainty."
    )


def _candidate_evidence(
    artist: dict[str, Any],
    records: dict[str, list[dict[str, Any]]],
    lots: list[Lot],
    name: str,
) -> list[Evidence]:
    rows: list[dict[str, str]] = []
    seed_url = str(artist.get("source_url") or "")
    if seed_url:
        rows.append(
            {
                "claim": f"bundled artist profile for {name} "
                f"(tier {artist.get('tier', '?')}, "
                f"{artist.get('exhibitions_count', 0)} exhibitions)",
                "source_url": seed_url,
                "retrieved_at": utc_now(),
                "access_status": "bundled_seed",
            }
        )
    rows.extend(public_data.evidence_for(name, limit=4))
    for lot in lots[:2]:
        rows.append(
            {
                "claim": f"synthetic illustrative comparable {lot.id}: "
                f"{lot.title or 'untitled'} ({lot.sale_date or 'date unrecorded'})",
                "source_url": lot.source_url or "local://seed/lot",
                "retrieved_at": lot.retrieved_at or utc_now(),
                "access_status": "local_seed",
            }
        )
    result: list[Evidence] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        key = (row.get("source_url", ""), row.get("claim", ""))
        if key in seen:
            continue
        seen.add(key)
        result.append(Evidence.from_dict(row))
    return result[:8]


def _candidate_gaps(
    artist: dict[str, Any],
    records: dict[str, list[dict[str, Any]]],
    lots: list[Lot],
    name: str,
    budget_usd: float | None,
) -> list[str]:
    gaps: list[str] = []
    if not lots:
        gaps.append(f"{name}: no bundled price comparables; budget band unavailable.")
    if not _record_count(records):
        gaps.append(f"{name}: no bundled public collection or authority records matched.")
    gaps.extend(public_data.artist_gaps(name))
    if artist.get("reception_quote_gap"):
        gaps.append(f"{name}: verbatim critical reception not sourced in bundled data.")
    if budget_usd is None:
        gaps.append(
            "No budget supplied; budget fit was scored neutrally and cannot be "
            "interpreted as affordability."
        )
    return sorted(set(gaps))


def _flags(names: list[str]) -> list[str]:
    flags: list[str] = []
    if any(public_data.provenance_chain(name) for name in names):
        flags.append("museum custody narrative requires human review")
    return flags


def _checked_databases(names: list[str]) -> list[str]:
    found: list[str] = []
    for name in names:
        for entry in public_data.checked_databases_for(name):
            if entry not in found:
                found.append(entry)
    return found


def build_radar(query: dict[str, Any] | None = None) -> AcquisitionRadar:
    """Build a ranked radar from bundled data without calling any network source.

    Query keys: ``artist`` (optional filter), ``budget_usd`` (optional), and
    ``limit`` (maximum candidates). Synthetic price bands are in real 2026 USD.
    """
    query = dict(query or {})
    artist_filter = str(query.get("artist") or "").strip()
    try:
        budget_usd = float(query["budget_usd"]) if query.get("budget_usd") else None
    except (TypeError, ValueError):
        budget_usd = None
    try:
        limit = max(1, min(int(query.get("limit", 10)), len(_seed_artists()) or 1))
    except (TypeError, ValueError):
        limit = 10

    artists = _seed_artists()
    if artist_filter:
        norm = normalize_artist(artist_filter)
        matched = [
            artist for artist in artists
            if norm in {normalize_artist(name) for name in _names_for(artist)}
        ]
        if not matched:
            matched = [{"name": artist_filter}]
    else:
        matched = artists

    lots = _seed_lots()
    candidates: list[AcquisitionCandidate] = []
    for artist in matched:
        name = str(artist.get("name") or "Unknown artist")
        artist_lots = [
            lot for lot in lots
            if normalize_artist(lot.artist) in {
                normalize_artist(item) for item in _names_for(artist)
            }
        ]
        names = _names_for(artist)
        records = _merged_public_records(names)
        flags = _flags(names)
        low, point, high, price_basis = _budget_from_lots(artist_lots)
        tags = [str(item) for item in (artist.get("tags") or [])]
        profile = f"{_medium_profile(artist_lots, tags)} by {name} — profile only"
        score = _score(artist, records, artist_lots, budget_usd, point, flags)
        signal = "watch" if score >= 70 and _record_count(records) else "educational_only"
        candidates.append(
            AcquisitionCandidate(
                artist=name,
                target_profile=profile,
                movement=str(artist.get("movement") or "Unclassified"),
                score=score,
                signal_type=signal,
                confidence="low",
                budget_low_usd=low,
                budget_point_usd=point,
                budget_high_usd=high,
                price_basis=price_basis,
                why=_why(artist, records, profile),
                where=_where(records),
                when=_when(artist_lots),
                how=_how(),
                evidence=_candidate_evidence(artist, records, artist_lots, name),
                coverage_gaps=_candidate_gaps(
                    artist, records, artist_lots, name, budget_usd
                ),
                provenance_flags=flags,
                checked_databases=_checked_databases(names),
                source_record_counts={
                    kind: len(rows) for kind, rows in records.items()
                },
            )
        )

    candidates.sort(key=lambda item: (-item.score, item.artist.casefold()))
    selected = candidates[:limit]
    for rank, candidate in enumerate(selected, 1):
        candidate.rank = rank

    snapshot = public_data.load_snapshot()["sources"]
    gaps = sorted(
        set(
            _GLOBAL_GAPS
            + list(public_data.collection_gaps())
            + [gap for item in selected for gap in item.coverage_gaps]
        )
    )
    return AcquisitionRadar(
        generated_at=utc_now(),
        query={
            "artist": artist_filter,
            "budget_usd": budget_usd,
            "limit": limit,
        },
        candidates=selected,
        coverage_gaps=gaps,
        sources=public_data.source_catalog(),
        snapshot_retrieved_at=str(snapshot.get("retrieved_at") or ""),
    )
