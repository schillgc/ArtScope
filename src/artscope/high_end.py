"""High-end, blue-chip, and trophy fine-art intelligence from live auction lots.

Sotheby's Buy Now marketplace carries very few paintings or works above
$100,000, whereas its public auction-lot index (``prod_lots``) exposes tens
of thousands of major, seven-figure ($1M+), and eight-figure ($10M+) fine-art
lots across Paintings, Sculptures, Works on Paper, Prints, Photographs, and
Mixed Media.

Every estimate is preserved in both nominal currency and ECB-converted USD.
Closed-lot sale prices are reported ONLY when the public GraphQL endpoint marks
them ``ResultVisible``; hidden results are surfaced as named gaps rather than
guessed or filled. The evidence score is intentionally price-neutral so major
museum-grade works are never penalized for being high-value.
"""

from __future__ import annotations

import json
import urllib.parse
from dataclasses import asdict, dataclass, field
from typing import Any

from artscope.config import Config, load_config
from artscope.evidence import utc_now
from artscope.live_listings import (
    APP_ID,
    ART_TYPES,
    FX_URL,
    GRAPHQL_URL,
    LOT_BASE,
    LOT_INDEX,
    SEARCH_URL,
    _algolia_key,
    _authority,
    _fetch,
    _graphql_results,
    _to_usd,
    _usd_rates,
    plain,
)
from artscope.normalize import normalize_artist

_ART_TYPE_SET = set(ART_TYPES)

HIGH_END_TIERS: dict[str, tuple[str, float]] = {
    "all_high_end": ("High-end ($100k+)", 100_000.0),
    "major": ("Major ($500k+)", 500_000.0),
    "blue_chip": ("Blue-chip ($1M+)", 1_000_000.0),
    "trophy": ("Trophy ($10M+)", 10_000_000.0),
}

_STATE_FILTERS: dict[str, list[str]] = {
    "active": ["lotState:Published", "lotState:Opened"],
    "closed": ["lotState:Closed"],
    "all": [],
}

_MAX_GQL_LOOKUP = 25
_MAX_AUTHORITY_LOOKUP = 20

HIGH_END_METHOD = (
    "High-end evidence score (0-100, price-neutral) = Wikidata authority 0-35 "
    "+ estimate & result transparency 0-30 (published nominal+USD estimate band, "
    "source URL, live FX date, visible realized price when closed) "
    "+ catalogue context 0-20 (department, auction name, location, date, lot state) "
    "+ tier & market visibility 0-15 (verified public fine-art category and sale type). "
    "Higher price never lowers a score."
)


@dataclass
class HighEndLot:
    """One verified high-end fine-art auction lot with nominal + USD estimates."""

    id: str
    artist: str
    title: str
    art_type: str
    department: str
    auction_name: str
    auction_location: str
    auction_date: str
    auction_type: str
    auction_state: str
    lot_state: str
    lot_number: str
    currency: str
    estimate_low_nominal: float | None
    estimate_high_nominal: float | None
    estimate_low_usd: float | None
    estimate_high_usd: float | None
    estimate_midpoint_usd: float | None
    tier_label: str
    result_status: str
    realized_price_usd: float | None
    realized_price_nominal: float | None
    source_url: str
    retrieved_at: str
    evidence_score: float
    score_breakdown: dict[str, float] = field(default_factory=dict)
    signal_type: str = "watch"
    confidence: str = "medium"
    authority: dict[str, str] = field(default_factory=dict)
    evidence: list[dict[str, str]] = field(default_factory=list)
    coverage_gaps: list[str] = field(default_factory=list)
    where_to_purchase: str = ""
    when_to_purchase: str = ""
    how_to_purchase: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_ledger_item(self) -> dict[str, Any]:
        """Adapt this lot into a snapshot compatible with ``artscope.ledger``."""
        return {
            "id": f"sothebys-lot-{self.id}",
            "artist": self.artist,
            "title": self.title,
            "asking_price_usd": self.realized_price_usd or self.estimate_midpoint_usd,
            "sale_status": self.lot_state.lower(),
            "source_url": self.source_url,
            "retrieved_at": self.retrieved_at,
            "available_quantity": 1 if self.lot_state in {"Published", "Opened"} else 0,
            "benchmark": {
                "benchmark_kind": "published high-end auction estimate band",
                "median_estimate_low_usd": self.estimate_low_usd,
                "median_estimate_high_usd": self.estimate_high_usd,
                "median_estimate_usd": self.estimate_midpoint_usd,
                "lot_count": 1 if self.realized_price_usd else 0,
                "estimate_count": 1 if self.estimate_midpoint_usd else 0,
                "hidden_result_count": 1 if self.result_status == "ResultHidden" else 0,
                "source_urls": [self.source_url] if self.source_url else [],
                "retrieved_at": self.retrieved_at,
            },
            "provenance_risk": {
                "flags": [],
                "coverage_gaps": list(self.coverage_gaps),
            },
            "evidence": list(self.evidence),
        }


@dataclass
class HighEndFeed:
    """Result container for a high-end fine-art auction query."""

    generated_at: str
    retrieved_at: str
    query: dict[str, Any]
    total_available: int = 0
    fx_date: str = ""
    fx_url: str = ""
    lots: list[HighEndLot] = field(default_factory=list)
    sources: list[dict[str, Any]] = field(default_factory=list)
    coverage_gaps: list[str] = field(default_factory=list)
    method: str = HIGH_END_METHOD

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "retrieved_at": self.retrieved_at,
            "query": dict(self.query),
            "total_available": self.total_available,
            "fx_date": self.fx_date,
            "fx_url": self.fx_url,
            "method": self.method,
            "lots": [lot.to_dict() for lot in self.lots],
            "sources": [dict(s) for s in self.sources],
            "coverage_gaps": list(self.coverage_gaps),
        }


def tier_for_estimate(estimate_usd: float | None) -> str:
    if estimate_usd is None:
        return "Unestimated"
    if estimate_usd >= 10_000_000:
        return "Trophy ($10M+)"
    if estimate_usd >= 1_000_000:
        return "Blue-chip ($1M+)"
    if estimate_usd >= 500_000:
        return "Major ($500k+)"
    if estimate_usd >= 100_000:
        return "High-end ($100k+)"
    return "Under $100k"


def _pick_art_type(raw_types: Any) -> str:
    if isinstance(raw_types, list):
        for item in raw_types:
            if str(item) in _ART_TYPE_SET:
                return str(item)
    return "Fine Art"


def _score_high_end(
    *,
    authority: dict[str, str],
    has_estimate_usd: bool,
    has_realized: bool,
    source_url: str,
    fx_date: str,
    department: str,
    auction_name: str,
    auction_location: str,
    auction_date: str,
    art_type: str,
    auction_type: str,
) -> tuple[float, dict[str, float], str, str]:
    exact = authority.get("exact") == "yes"
    art_role = authority.get("art_role") == "yes"
    documented = bool(authority.get("description") and authority.get("url"))
    if exact and art_role:
        auth_pts = 35.0 if documented else 30.0
    elif exact:
        auth_pts = 24.0 if documented else 20.0
    elif authority:
        auth_pts = 12.0 if authority.get("url") else 8.0
    else:
        auth_pts = 0.0

    transparency = (
        (12.0 if has_estimate_usd else 0.0)
        + (8.0 if has_realized else 0.0)
        + (6.0 if source_url else 0.0)
        + (4.0 if fx_date else 0.0)
    )
    context = (
        (5.0 if department else 0.0)
        + (5.0 if auction_name else 0.0)
        + (5.0 if auction_location else 0.0)
        + (5.0 if auction_date else 0.0)
    )
    visibility = (10.0 if art_type in _ART_TYPE_SET else 4.0) + (5.0 if auction_type else 0.0)

    breakdown = {
        "Authority (0-35)": auth_pts,
        "Estimate & result transparency (0-30)": transparency,
        "Catalogue context (0-20)": context,
        "Market visibility (0-15)": visibility,
    }
    score = round(sum(breakdown.values()), 1)
    signal = "opportunity" if score >= 75 and exact and has_estimate_usd else ("watch" if score >= 55 else "educational_only")
    confidence = "medium" if exact and has_estimate_usd and source_url else "low"
    return score, breakdown, signal, confidence


def _parse_number(value: Any) -> float | None:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if num > 0 else None


def _lot_source_url(hit: dict[str, Any]) -> str:
    slug = str(hit.get("slug") or "").strip()
    if slug.startswith(("http://", "https://")):
        return slug
    if slug.startswith("/"):
        return f"{LOT_BASE}{slug}"
    return ""


def _extract_graphql_result(gql_row: dict[str, Any] | None, rates: dict[str, float]) -> tuple[str, float | None, float | None]:
    if not isinstance(gql_row, dict):
        return "not_queried", None, None
    sold = ((gql_row.get("bidState") or {}).get("sold")) or {}
    typename = str(sold.get("__typename") or "")
    if typename == "ResultVisible":
        price_obj = sold.get("finalPrice") or sold.get("premiumsPrice") or {}
        if isinstance(price_obj, dict):
            amount = _parse_number(price_obj.get("amount"))
            currency = str(price_obj.get("currency") or "USD").upper()
            usd = _to_usd(amount, currency, rates) if amount is not None else None
            return "ResultVisible", amount, usd
        return "ResultVisible", None, None
    if typename == "ResultHidden":
        return "ResultHidden", None, None
    if typename:
        return typename, None, None
    return "no_result_published", None, None


def load_high_end_auctions(
    query: dict[str, Any] | None = None,
    *,
    config: Config | None = None,
) -> HighEndFeed:
    """Query Sotheby's public auction-lot index for high-end fine art."""
    query = dict(query or {})
    config = config or load_config()
    tier_key = str(query.get("tier") or "blue_chip")
    if tier_key not in HIGH_END_TIERS:
        tier_key = "blue_chip"
    _, default_min = HIGH_END_TIERS[tier_key]
    min_usd = _parse_number(query.get("min_estimate_usd")) or default_min
    max_usd = _parse_number(query.get("max_estimate_usd"))
    status = str(query.get("status") or "all").lower()
    if status not in _STATE_FILTERS:
        status = "all"
    search_text = str(query.get("search") or "").strip()
    try:
        limit = max(1, min(int(query.get("limit", 25)), 100))
    except (TypeError, ValueError):
        limit = 25
    art_types = [str(item) for item in (query.get("art_types") or ART_TYPES)]
    art_types = [item for item in art_types if item in _ART_TYPE_SET] or list(ART_TYPES)

    retrieved = utc_now()
    feed = HighEndFeed(
        generated_at=retrieved,
        retrieved_at=retrieved,
        query={
            "tier": tier_key,
            "min_estimate_usd": min_usd,
            "max_estimate_usd": max_usd,
            "status": status,
            "search": search_text,
            "art_types": art_types,
            "limit": limit,
        },
        sources=[
            {
                "name": "Sotheby's auction-lot index (prod_lots)",
                "role": "high-end estimates, departments, locations, sale dates",
                "url": "https://www.sothebys.com/en/calendar",
                "status": "pending",
                "retrieved_at": retrieved,
            },
            {
                "name": "Sotheby's public GraphQL lot endpoint",
                "role": "visible realized prices with buyer's premium",
                "url": GRAPHQL_URL,
                "status": "pending",
                "retrieved_at": retrieved,
            },
            {
                "name": "Wikidata public entity search",
                "role": "creator authority cross-check",
                "url": "https://www.wikidata.org/w/api.php",
                "status": "pending",
                "retrieved_at": retrieved,
            },
            {
                "name": "Frankfurter ECB FX rates",
                "role": "nominal currency conversion to USD",
                "url": FX_URL,
                "status": "pending",
                "retrieved_at": retrieved,
            },
        ],
    )

    if not config.enable_network:
        for source in feed.sources:
            source["status"] = "network_disabled"
        feed.coverage_gaps = [
            "High-end auctions: network access is disabled in this session.",
            "No live auction estimates or realized prices are shown offline.",
        ]
        return feed

    gaps: list[str] = []
    try:
        key = _algolia_key(config)
    except Exception as exc:  # noqa: BLE001
        for source in feed.sources:
            if source["name"].startswith("Sotheby's"):
                source["status"] = f"unavailable ({type(exc).__name__})"
        feed.coverage_gaps = [f"High-end auctions: could not read public search key ({type(exc).__name__})"]
        return feed

    try:
        rates, fx_date, fx_url = _usd_rates(config)
        feed.fx_date = fx_date
        feed.fx_url = fx_url
        feed.sources[3]["status"] = f"public_access (ECB {fx_date})"
    except Exception as exc:  # noqa: BLE001
        rates, fx_date = {"USD": 1.0}, ""
        gaps.append(f"FX rates: live ECB feed failed ({type(exc).__name__}); non-USD lots cannot be converted.")
        feed.sources[3]["status"] = f"unavailable ({type(exc).__name__})"

    # Filter conservatively at the index level (approximate nominal floor) then
    # apply the exact ECB-converted USD band after fetching.
    facet_filters: list[Any] = [
        [f"objectTypes:{t}" for t in art_types],
        ["withdrawn:false"],
        ["isHidden:false"],
    ]
    if _STATE_FILTERS[status]:
        facet_filters.append(_STATE_FILTERS[status])
    numeric_filters = [f"highEstimate>={int(min_usd * 0.6)}"]
    if max_usd is not None:
        numeric_filters.append(f"lowEstimate<={int(max_usd * 1.5)}")

    hits: list[dict[str, Any]] = []
    fetch_per_page = min(100, max(40, limit * 2))
    params = {
        "query": search_text,
        "hitsPerPage": fetch_per_page,
        "page": 0,
        "facetFilters": json.dumps(facet_filters),
        "numericFilters": json.dumps(numeric_filters),
        "x-algolia-application-id": APP_ID,
        "x-algolia-api-key": key,
    }
    url = f"{SEARCH_URL}/{LOT_INDEX}?" + urllib.parse.urlencode(params)
    try:
        payload = json.loads(_fetch(url, config))
        feed.total_available = int(payload.get("nbHits") or 0)
        hits = [item for item in (payload.get("hits") or []) if isinstance(item, dict)]
        feed.sources[0]["status"] = "public_access"
    except Exception as exc:  # noqa: BLE001
        feed.sources[0]["status"] = f"unavailable ({type(exc).__name__})"
        feed.coverage_gaps = [f"High-end auctions: search request failed ({type(exc).__name__})"]
        return feed

    excluded_test = 0
    excluded_fx = 0
    candidates: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for hit in hits:
        lot_id = str(hit.get("objectID") or "").strip()
        if not lot_id or lot_id in seen_ids:
            continue
        seen_ids.add(lot_id)
        if hit.get("isTestLot") or hit.get("withdrawn") or hit.get("isHidden"):
            excluded_test += 1
            continue
        if hit.get("estimateUponRequest"):
            continue
        currency = str(hit.get("currency") or "USD").upper()
        low_nom = _parse_number(hit.get("lowEstimate"))
        high_nom = _parse_number(hit.get("highEstimate"))
        low_usd = _to_usd(low_nom, currency, rates) if low_nom is not None else None
        high_usd = _to_usd(high_nom, currency, rates) if high_nom is not None else None
        if high_usd is None and low_usd is None:
            excluded_fx += 1
            continue
        ref_usd = high_usd or low_usd
        if ref_usd is None or ref_usd < min_usd:
            continue
        if max_usd is not None and (low_usd or ref_usd) > max_usd:
            continue
        candidates.append({
            "hit": hit,
            "id": lot_id,
            "currency": currency,
            "low_nom": low_nom,
            "high_nom": high_nom,
            "low_usd": round(low_usd, 2) if low_usd is not None else None,
            "high_usd": round(high_usd, 2) if high_usd is not None else None,
            "mid_usd": round((low_usd + high_usd) / 2.0, 2) if (low_usd is not None and high_usd is not None) else round(ref_usd, 2),
        })

    # Rank highest-estimate works first so trophy & blue-chip works surface cleanly.
    candidates.sort(key=lambda item: -(item["high_usd"] or item["mid_usd"] or 0.0))
    selected = candidates[:limit]

    # Query GraphQL for realized results on the top selected lots.
    gql_ids = [item["id"] for item in selected[:_MAX_GQL_LOOKUP]]
    gql_map = _graphql_results(gql_ids, config) if gql_ids else {}
    feed.sources[1]["status"] = "public_access (visible results only)"

    # Cache Wikidata authority per unique creator (capped for latency).
    authority_cache: dict[str, dict[str, str]] = {}
    auth_lookups = 0
    for item in selected:
        hit = item["hit"]
        creators = hit.get("creators") or []
        artist = plain(hit.get("creatorsDisplayTitle") or (creators[0] if creators else "")) or "Creator not published"
        ckey = normalize_artist(artist)
        if ckey and ckey not in authority_cache and artist != "Creator not published" and auth_lookups < _MAX_AUTHORITY_LOOKUP:
            authority_cache[ckey] = _authority(artist, config)
            auth_lookups += 1
        authority = authority_cache.get(ckey, {})

        title = plain(hit.get("title")) or "(untitled lot)"
        art_type = _pick_art_type(hit.get("objectTypes"))
        depts = hit.get("departments") or []
        department = plain(depts[0]) if depts else ""
        auction_name = plain(hit.get("auctionName"))
        auction_location = plain(hit.get("auctionLocation"))
        auction_date = str(hit.get("auctionDate") or "")
        auction_type = plain(hit.get("auctionType"))
        auction_state = plain(hit.get("auctionState"))
        lot_state = plain(hit.get("lotState"))
        lot_number = str(hit.get("lotDisplayNumber") or hit.get("lotNr") or "")
        source_url = _lot_source_url(hit)

        result_status, realized_nom, realized_usd = _extract_graphql_result(gql_map.get(item["id"]), rates)
        has_realized = result_status == "ResultVisible" and realized_usd is not None

        score, breakdown, signal, confidence = _score_high_end(
            authority=authority,
            has_estimate_usd=True,
            has_realized=has_realized,
            source_url=source_url,
            fx_date=fx_date,
            department=department,
            auction_name=auction_name,
            auction_location=auction_location,
            auction_date=auction_date,
            art_type=art_type,
            auction_type=auction_type,
        )

        item_gaps = [
            "Condition report, full provenance, legal title, and guarantees are not published in this index; verify with the specialist department.",
        ]
        if result_status == "ResultHidden":
            item_gaps.append("Realized sale price is marked ResultHidden by Sotheby's; not guessed or substituted.")
        if not authority:
            item_gaps.append("No live Wikidata authority match returned for this creator.")
        if item["currency"] != "USD" and fx_date:
            item_gaps.append(f"Estimate converted from nominal {item['currency']} using ECB rate ({fx_date}); nominal figures preserved separately.")

        evidence: list[dict[str, str]] = []
        if source_url:
            evidence.append({
                "claim": (
                    f"Published {item['currency']} estimate "
                    f"{item['low_nom'] or 0:,.0f}–{item['high_nom'] or 0:,.0f} "
                    f"(approx ${item['low_usd'] or 0:,.0f}–${item['high_usd'] or 0:,.0f} USD)"
                ),
                "source_url": source_url,
                "retrieved_at": retrieved,
                "access_status": "public_access",
            })
        if has_realized:
            evidence.append({
                "claim": f"Visible realized price ${realized_usd:,.0f} USD (with buyer's premium)",
                "source_url": source_url or GRAPHQL_URL,
                "retrieved_at": retrieved,
                "access_status": "public_access",
            })
        if authority.get("url"):
            evidence.append({
                "claim": f"Wikidata entity {authority.get('qid')}: {authority.get('description') or authority.get('label')}",
                "source_url": authority["url"],
                "retrieved_at": retrieved,
                "access_status": "public_access",
            })

        where = (
            f"Sotheby's {auction_location or 'Global'} — {auction_name or 'Auction lot'}"
            + (f" (Lot {lot_number})" if lot_number else "")
        )
        when = (
            f"Auction date: {auction_date or 'unrecorded'} · lot state: {lot_state or 'unknown'}"
            + (f" · auction state: {auction_state}" if auction_state else "")
        )
        how = [
            f"Open the official lot page: {source_url or 'URL unavailable'}.",
            "Request the specialist condition report, full provenance dossier, restitution/HEAR Act screening, and export-license status.",
            "Confirm buyer's premium tiers, applicable taxes, framing/crating, transit insurance, and guarantee/reserve disclosures.",
            "Register and bid directly with the auction house; ArtScope never places bids or handles funds.",
        ]

        feed.lots.append(
            HighEndLot(
                id=item["id"],
                artist=artist,
                title=title,
                art_type=art_type,
                department=department,
                auction_name=auction_name,
                auction_location=auction_location,
                auction_date=auction_date,
                auction_type=auction_type,
                auction_state=auction_state,
                lot_state=lot_state,
                lot_number=lot_number,
                currency=item["currency"],
                estimate_low_nominal=item["low_nom"],
                estimate_high_nominal=item["high_nom"],
                estimate_low_usd=item["low_usd"],
                estimate_high_usd=item["high_usd"],
                estimate_midpoint_usd=item["mid_usd"],
                tier_label=tier_for_estimate(item["high_usd"] or item["mid_usd"]),
                result_status=result_status,
                realized_price_usd=round(realized_usd, 2) if realized_usd is not None else None,
                realized_price_nominal=realized_nom,
                source_url=source_url,
                retrieved_at=retrieved,
                evidence_score=score,
                score_breakdown=breakdown,
                signal_type=signal,
                confidence=confidence,
                authority=authority,
                evidence=evidence,
                coverage_gaps=item_gaps,
                where_to_purchase=where,
                when_to_purchase=when,
                how_to_purchase=how,
            )
        )

    feed.sources[2]["status"] = "public_access"
    if excluded_test:
        gaps.append(f"{excluded_test} test, hidden, or withdrawn lots excluded.")
    if excluded_fx:
        gaps.append(f"{excluded_fx} lots could not be converted to USD and were excluded.")
    gaps.append("Christie's, Phillips, and Bonhams high-end sales have no keyless public API integrated; use ARTSCOPE_MCP_SERVERS for licensed feeds.")
    gaps.append("Estimate-upon-request lots are excluded because no numerical estimate band is published.")
    feed.coverage_gaps = sorted(set(gaps))
    return feed
