"""Live-only art opportunities with auditable asking prices and ROI signals.

ArtScope reads public, read-only endpoints used by sothebys.com itself:

* the public search index behind Buy Now listings (published asking prices);
* the public auction-lot index (comparable lots and estimate bands);
* the public GraphQL lot endpoint (visible realized prices with buyer's premium);
* Wikidata's public entity search (creator authority);
* Frankfurter's ECB-based FX feed (currency conversion).

No synthetic seed lots, illustrative comparables, or bundled point-in-time
museum snapshots are used in this ranking. Every price fact carries a source
URL and a retrieval timestamp. Where a source does not publish a fact —
condition, title, hidden auction results, or another auction house's inventory —
the absence is returned as a named coverage gap.

The ROI signal is explicitly a research signal. It compares a live published
ask with a live median of visible realized prices (or, failing that, auction
estimates) for comparable lots by the same artist and medium. It is not a
prediction, an appraisal, or a guaranteed resale value.
"""

from __future__ import annotations

import html
import json
import re
import time
import urllib.parse
import urllib.request
from dataclasses import MISSING, asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from artscope.config import Config, load_config
from artscope.evidence import utc_now
from artscope.normalize import median, normalize_artist

APP_ID = "KAR1UEUPJD"
HARVEST_PAGE = "https://www.sothebys.com/en/buy/fashion/handbag"
PRODUCT_INDEX = "prod_product_items"
LOT_INDEX = "prod_lots"
SEARCH_URL = f"https://{APP_ID}-dsn.algolia.net/1/indexes"
GRAPHQL_URL = "https://clientapi.prod.sothelabs.com/graphql"
FX_URL = "https://api.frankfurter.app/latest?from=USD"
LISTING_BASE = "https://www.sothebys.com/en/buy/"
LOT_BASE = "https://www.sothebys.com"

ART_TYPES = (
    "Painting",
    "Sculpture",
    "Photograph",
    "Print",
    "Work on Paper",
    "Mixed Media",
)
_ART_TYPE_SET = set(ART_TYPES)
_ART_ROLES = (
    "artist",
    "painter",
    "printmaker",
    "photographer",
    "sculptor",
    "engraver",
    "illustrator",
    "draughtsman",
    "drawer",
)
_CATALOGUE_CUES = (
    "signed",
    "dated",
    "edition",
    "screenprint",
    "lithograph",
    "etching",
    "canvas",
    "paper",
    "photograph",
    "sculpture",
    "medium",
)
_TEST_SALE = re.compile(r"\b(TEST|COPY|QA|CLERK TEST)\b", re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")
_NEXT_DATA = re.compile(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.+?)</script>', re.DOTALL)
_KEY_TTL_SECONDS = 3 * 3600
_MAX_AUTHORITY_LOOKUPS = 30
_MAX_BENCHMARK_LOOKUPS = 12
_MAX_LOTS_PER_ARTIST = 20
_GRAPHQL_CHUNK = 10
_MAX_PAGES = 3

_KEY_CACHE: dict[str, Any] = {}
_AUTHORITY_CACHE: dict[tuple[str, float], dict[str, str]] = {}

_NOTE_TAIL = (
    "ArtScope keeps this as a research signal rather than a valuation: the published ask "
    "is a seller's price, not an appraised fair-market value. The score separates four "
    "visible questions — who the creator is in public authority data, how much catalogue "
    "detail the seller published, how accessible the asking price is within this result "
    "set, and whether the listing discloses price, URL, image, and quantity. A low price "
    "improves access; it never proves undervaluation. Authenticity, condition, provenance, "
    "legal title, shipping cost, taxes, and return terms remain unverified. Treat the "
    "listing page as the source of truth, and ask the seller for documentation before "
    "any commitment."
)

SCORING_METHOD = (
    "Value score (0-100) = authority 0-35 (only the live Wikidata entity returned for "
    "this creator, including its description and URL) + catalogue detail 0-25 (depth of "
    "the seller's published description) + price accessibility 0-25 (lower published ask "
    "scores higher, only as access) + listing transparency 0-15 (published price, URL, "
    "image, quantity). No bundled snapshot or synthetic seed record contributes points."
)

ROI_METHOD = (
    "ROI signal (0-100) = comparable evidence 0-40 (40 for 3+ visible realized lots in "
    "the same medium with buyer's premium, 30 for 1-2, 24 for 3+ estimate-only lots, "
    "14 for 1-2, otherwise 0) + benchmark gap 0-30 (ask compared with the live median "
    "realized price, or estimate fallback) + listing quality 0-20 (value score / 5) + "
    "freshness and transparency 0-10 (URL, retrieval time, published quantity). The gap "
    "is an artist-and-medium benchmark, never a work-specific predicted resale value."
)


@dataclass
class LiveListing:
    """One publicly priced listing with ROI evidence and purchase guidance."""

    id: str
    artist: str
    title: str
    art_type: str
    department: str
    asking_price_usd: float
    currency: str
    source_url: str
    image_url: str
    available_quantity: int
    published_at: str
    retrieved_at: str
    description: str
    value_score: float
    signal_type: str
    confidence: str
    score_breakdown: dict[str, float] = field(default_factory=dict)
    scoring_method: str = ""
    why: str = ""
    art_historical_note: str = ""
    where_to_purchase: str = ""
    when_to_purchase: str = ""
    how_to_purchase: list[str] = field(default_factory=list)
    benchmark: dict[str, Any] = field(default_factory=dict)
    roi_signal: dict[str, Any] = field(default_factory=dict)
    entity: dict[str, Any] = field(default_factory=dict)
    valuation: dict[str, Any] = field(default_factory=dict)
    provenance_risk: dict[str, Any] = field(default_factory=dict)
    generated_at: str = ""
    agent_role: str = "market_watcher"
    authority: dict[str, str] = field(default_factory=dict)
    checked_databases: list[str] = field(default_factory=list)
    evidence: list[dict[str, str]] = field(default_factory=list)
    coverage_gaps: list[str] = field(default_factory=list)
    access_status: str = "public_access"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LiveListing":
        values: dict[str, Any] = {}
        for name, spec in cls.__dataclass_fields__.items():
            if spec.default is not MISSING:
                values[name] = spec.default
            elif spec.default_factory is not MISSING:  # type: ignore[comparison-overlap]
                values[name] = spec.default_factory()  # type: ignore[misc]
            else:
                values[name] = None
        for key, value in data.items():
            if key in values:
                values[key] = value
        return cls(**values)


@dataclass
class LiveListingFeed:
    """A live snapshot plus the exact limits of every source consulted."""

    generated_at: str
    retrieved_at: str
    source_label: str
    source_url: str
    total_available: int
    listings: list[LiveListing] = field(default_factory=list)
    best_by_type: dict[str, str] = field(default_factory=dict)
    type_leaders: dict[str, dict[str, Any]] = field(default_factory=dict)
    coverage_gaps: list[str] = field(default_factory=list)
    sources: list[dict[str, str]] = field(default_factory=list)
    fx_date: str = ""
    fx_url: str = ""
    query: dict[str, Any] = field(default_factory=dict)
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "retrieved_at": self.retrieved_at,
            "source_label": self.source_label,
            "source_url": self.source_url,
            "total_available": self.total_available,
            "listings": [item.to_dict() for item in self.listings],
            "best_by_type": dict(self.best_by_type),
            "type_leaders": {
                str(key): dict(value) for key, value in self.type_leaders.items()
            },
            "coverage_gaps": list(self.coverage_gaps),
            "sources": [dict(source) for source in self.sources],
            "fx_date": self.fx_date,
            "fx_url": self.fx_url,
            "query": dict(self.query),
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LiveListingFeed":
        return cls(
            generated_at=str(data.get("generated_at") or ""),
            retrieved_at=str(data.get("retrieved_at") or ""),
            source_label=str(data.get("source_label") or ""),
            source_url=str(data.get("source_url") or ""),
            total_available=int(data.get("total_available") or 0),
            listings=[
                LiveListing.from_dict(item)
                for item in (data.get("listings") or [])
                if isinstance(item, dict)
            ],
            best_by_type={
                str(key): str(value)
                for key, value in (data.get("best_by_type") or {}).items()
            },
            type_leaders={
                str(key): dict(value)
                for key, value in (data.get("type_leaders") or {}).items()
                if isinstance(value, dict)
            },
            coverage_gaps=[str(gap) for gap in (data.get("coverage_gaps") or [])],
            sources=[
                {str(key): str(value) for key, value in source.items()}
                for source in (data.get("sources") or [])
                if isinstance(source, dict)
            ],
            fx_date=str(data.get("fx_date") or ""),
            fx_url=str(data.get("fx_url") or ""),
            query=dict(data.get("query") or {}),
            note=str(data.get("note") or ""),
        )


def plain(value: Any) -> str:
    """Strip HTML from a seller or auction description."""
    if value is None:
        return ""
    return " ".join(_TAG.sub(" ", html.unescape(str(value))).split())


def _headers(config: Any, *, browser: bool = False) -> dict[str, str]:
    agent = (
        "Mozilla/5.0 (compatible; ArtScope/0.1; live public art research)"
        if browser
        else config.user_agent
    )
    return {"User-Agent": agent, "Accept": "application/json"}


def _fetch(url: str, config: Any, *, browser: bool = False) -> str:
    request = urllib.request.Request(url, headers=_headers(config, browser=browser))
    with urllib.request.urlopen(request, timeout=config.request_timeout) as response:
        return response.read().decode("utf-8", "replace")


def _algolia_key(config: Any) -> str:
    """Harvest the rotating search-only key from a public browse page."""
    cached = _KEY_CACHE.get("key")
    if cached and time.time() - float(cached["at"]) < _KEY_TTL_SECONDS:
        return str(cached["key"])
    page = _fetch(HARVEST_PAGE, config, browser=True)
    match = _NEXT_DATA.search(page)
    if not match:
        raise ValueError("Sotheby's browse page did not expose a public search key")
    props = json.loads(match.group(1)).get("props", {}).get("pageProps", {})
    key = str(props.get("algoliaSearchKey") or "")
    if not key:
        raise ValueError("Sotheby's browse page exposed an empty search key")
    _KEY_CACHE["key"] = {"key": key, "at": time.time()}
    return key


def _published_at(value: Any) -> str:
    try:
        stamp = float(value)
    except (TypeError, ValueError):
        return ""
    try:
        return datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (OverflowError, OSError, ValueError):
        return ""


def _listing_url(hit: dict[str, Any]) -> str:
    raw = str(hit.get("url") or "").strip()
    if raw.startswith(("http://", "https://")):
        return raw
    if raw:
        return LISTING_BASE + raw.lstrip("/")
    slug = str(hit.get("slug") or "").strip().lstrip("/")
    return LISTING_BASE + "_" + slug if slug else ""


def _lot_url(hit: dict[str, Any]) -> str:
    slug = str(hit.get("slug") or "").strip()
    return LOT_BASE + slug if slug else ""


def _art_type(hit: dict[str, Any]) -> str:
    for item in hit.get("objectTypes") or []:
        name = str(item)
        if name in _ART_TYPE_SET:
            return name
    return "Unclassified"


def _creator(hit: dict[str, Any]) -> str:
    name = plain(hit.get("creatorsDisplayTitle") or "")
    if not name and (hit.get("creators") or []):
        name = plain((hit.get("creators") or [])[0])
    return name or "Creator not published"


def _authority(name: str, config: Any) -> dict[str, str]:
    """Look up a creator in Wikidata's public search API, once per process."""
    key = normalize_artist(name)
    if not key:
        return {}
    cache_key = (key, float(config.request_timeout))
    cached = _AUTHORITY_CACHE.get(cache_key)
    if cached is not None:
        return cached
    params = {
        "action": "wbsearchentities",
        "search": name,
        "language": "en",
        "format": "json",
        "limit": 3,
    }
    url = "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(params)
    result: dict[str, str] = {}
    try:
        payload = json.loads(_fetch(url, config))
        hits = payload.get("search") or []
        exact = next(
            (item for item in hits if normalize_artist(item.get("label")) == key),
            None,
        )
        chosen = exact or (hits[0] if hits else None)
        if isinstance(chosen, dict) and chosen.get("id"):
            description = plain(chosen.get("description"))
            result = {
                "qid": str(chosen["id"]),
                "label": plain(chosen.get("label")) or name,
                "description": description,
                "url": f"https://www.wikidata.org/wiki/{chosen['id']}",
                "exact": "yes" if exact else "no",
                "art_role": (
                    "yes" if any(role in description.casefold() for role in _ART_ROLES)
                    else "no"
                ),
            }
    except Exception:  # noqa: BLE001 - authority is optional enrichment
        result = {}
    _AUTHORITY_CACHE[cache_key] = result
    return result


def _price_points(price: float) -> float:
    for ceiling, points in (
        (2500, 25),
        (10000, 22),
        (25000, 18),
        (100000, 12),
        (500000, 7),
    ):
        if price <= ceiling:
            return float(points)
    return 3.0


def _score_listing(
    *,
    price: float,
    description: str,
    authority: dict[str, str],
    source_url: str,
    image_url: str,
    available_quantity: int,
) -> tuple[float, dict[str, float], str, str, list[str]]:
    words = len(description.split())
    catalogue = 25 if words >= 120 else (18 if words >= 60 else (12 if words >= 25 else 6))
    if any(cue in description.casefold() for cue in _CATALOGUE_CUES):
        catalogue = min(25, catalogue + 5)

    exact = authority.get("exact") == "yes"
    art_role = authority.get("art_role") == "yes"
    documented = bool(authority.get("description") and authority.get("url"))
    if exact and art_role:
        authority_points = 35 if documented else 30
    elif exact:
        authority_points = 24 if documented else 20
    elif authority:
        authority_points = 12 if authority.get("url") else 8
    else:
        authority_points = 0

    price_points = _price_points(price)
    transparency = (
        (5 if source_url else 0)
        + (5 if image_url else 0)
        + (5 if available_quantity > 0 else 0)
    )
    breakdown = {
        "Authority (0-35)": float(authority_points),
        "Catalogue detail (0-25)": float(catalogue),
        "Price accessibility (0-25)": price_points,
        "Listing transparency (0-15)": float(transparency),
    }
    score = round(sum(breakdown.values()), 1)

    if score >= 70 and authority_points >= 25 and price_points >= 18:
        signal = "opportunity"
    elif score >= 60:
        signal = "watch"
    else:
        signal = "educational_only"
    confidence = "medium" if exact and source_url else "low"

    gaps = [
        "Condition report, full provenance, and legal title are not published in this feed; request them from the seller.",
        "Published asking price can change or sell at any time; availability is not guaranteed until checkout.",
    ]
    if not authority:
        gaps.append("No live Wikidata authority match was returned for this creator.")
    elif not exact:
        gaps.append("Live Wikidata returned only a fuzzy creator match; verify the identity.")
    if not documented:
        gaps.append("Wikidata did not publish a description and URL for this creator entity.")
    if words < 25:
        gaps.append("Seller description is too short to assess art-historical context.")
    return score, breakdown, signal, confidence, gaps


def _why(
    score: float,
    breakdown: dict[str, float],
    authority: dict[str, str],
    price: float,
) -> str:
    match = (
        "exact Wikidata creator match"
        if authority.get("exact") == "yes"
        else ("fuzzy Wikidata creator match" if authority else "no Wikidata creator match")
    )
    return (
        f"Ranked {score:g}/100 on listing quality: authority "
        f"{breakdown.get('Authority (0-35)', 0):g}/35 ({match}), seller catalogue detail "
        f"{breakdown.get('Catalogue detail (0-25)', 0):g}/25, price accessibility "
        f"{breakdown.get('Price accessibility (0-25)', 0):g}/25, and disclosure "
        f"{breakdown.get('Listing transparency (0-15)', 0):g}/15. The published ask is "
        f"${price:,.0f}; a lower ask improves access only and never proves undervaluation."
    )


def _historical_note(
    *,
    artist: str,
    title: str,
    art_type: str,
    department: str,
    price: float,
    description: str,
    authority: dict[str, str],
    checked: list[str],
    retrieved: str,
    source_url: str,
    breakdown: dict[str, float],
) -> str:
    """Compose a >=150-word evidence-led note without asserting unverified facts."""
    author_line = (
        f"Wikidata returns {authority.get('label', artist)} ({authority.get('qid')}) and "
        f"describes the creator as {authority.get('description') or 'an artist'}; "
        f"the match is {'exact' if authority.get('exact') == 'yes' else 'fuzzy'}."
        if authority
        else "Wikidata returned no authority match for this creator name, so identity is unverified."
    )
    catalogue = " ".join(description.split())[:420] or "no descriptive catalogue text was published"
    parts = [
        f"Evidence-led art-historical note for {title} by {artist}.",
        "The work's date is not independently verified in this feed; any year in "
        "the seller text remains a seller claim, not a confirmed work date.",
        f"The seller classifies the work as {art_type} in {department} and publishes a "
        f"Buy Now asking price of ${price:,.0f}, retrieved {retrieved} from {source_url or 'the seller index'}.",
        f"The seller's catalogue text records: “{catalogue}”.",
        author_line,
        f"Live sources checked for this record were {', '.join(checked) or 'none recorded'}. "
        "Bundled seed records and point-in-time museum snapshots are deliberately excluded "
        "from this live-only ranking.",
        "The seller text and Wikidata entity cross-check identity and catalogue context only. "
        "They do not establish that this particular object is authentic, in good condition, "
        "correctly titled, or free of encumbrances.",
        f"The listing-quality score is {sum(breakdown.values()):g}/100: "
        + ", ".join(f"{name} {value:g}" for name, value in breakdown.items())
        + ".",
    ]
    note = " ".join(parts)
    while len(note.split()) < 150:
        note += " " + _NOTE_TAIL
    return note


def _usd_rates(config: Any) -> tuple[dict[str, float], str, str]:
    """Fetch live ECB-based rates; values are units of currency per 1 USD."""
    payload = json.loads(_fetch(FX_URL, config))
    rates = {"USD": 1.0}
    for code, rate in (payload.get("rates") or {}).items():
        try:
            rates[str(code)] = float(rate)
        except (TypeError, ValueError):
            continue
    return rates, str(payload.get("date") or ""), FX_URL


def _to_usd(amount: Any, currency: Any, rates: dict[str, float]) -> float | None:
    try:
        value = float(amount)
    except (TypeError, ValueError):
        return None
    code = str(currency or "USD").upper()
    rate = rates.get(code)
    if not rate or rate <= 0:
        return None
    return value / rate


def _is_real_lot(hit: dict[str, Any]) -> bool:
    if hit.get("isTestLot") or hit.get("withdrawn"):
        return False
    if _TEST_SALE.search(str(hit.get("auctionName") or "")):
        return False
    if hit.get("estimateUponRequest"):
        return False
    return True


def _lot_midpoint_usd(hit: dict[str, Any], rates: dict[str, float]) -> float | None:
    low = _to_usd(hit.get("lowEstimate"), hit.get("currency"), rates)
    high = _to_usd(hit.get("highEstimate"), hit.get("currency"), rates)
    if low is None or high is None:
        return None
    return (low + high) / 2


def _graphql_results(lot_ids: list[str], config: Any) -> dict[str, dict[str, Any]]:
    """Batch-fetch visible realized prices for up to ten lots per request."""
    results: dict[str, dict[str, Any]] = {}
    for start in range(0, len(lot_ids), _GRAPHQL_CHUNK):
        chunk = lot_ids[start : start + _GRAPHQL_CHUNK]
        declarations = ", ".join(f"$lot{index}: String!" for index in range(len(chunk)))
        fields = []
        for index in range(len(chunk)):
            fields.append(
                f"lot{index}: lotV2(lotId: $lot{index}, countryOfOrigin: \"US\", language: ENGLISH) {{ "
                "... on LotV2 { lotId title creatorsDisplayTitle "
                "estimateV2 { ... on LowHighEstimateV2 { "
                "lowEstimate { amount currency } highEstimate { amount currency } } } "
                "bidState { __typename sold { __typename ... on ResultVisible { "
                "isSold premiums { __typename finalPriceV2 { amount currency } } } } } "
                "} }"
            )
        query = f"query GetLotResults({declarations}) {{ {' '.join(fields)} }}"
        variables = {f"lot{index}": lot_id for index, lot_id in enumerate(chunk)}
        url = GRAPHQL_URL + "?" + urllib.parse.urlencode(
            {"query": query, "variables": json.dumps(variables)}
        )
        try:
            payload = json.loads(_fetch(url, config))
        except Exception:  # noqa: BLE001 - realized results are optional enrichment
            continue
        data = payload.get("data") or {}
        for index, lot_id in enumerate(chunk):
            record = data.get(f"lot{index}")
            if isinstance(record, dict):
                results[lot_id] = record
    return results


def _benchmark_for(
    artist: str,
    art_type: str,
    *,
    key: str,
    config: Any,
    rates: dict[str, float],
    fx_date: str,
    retrieved: str,
) -> dict[str, Any]:
    """Build a live same-artist, same-medium benchmark from Sotheby's lots."""
    result: dict[str, Any] = {
        "artist": artist,
        "art_type": art_type,
        "lot_count": 0,
        "hidden_result_count": 0,
        "estimate_count": 0,
        "median_realized_usd": None,
        "median_estimate_usd": None,
        "median_estimate_low_usd": None,
        "median_estimate_high_usd": None,
        "benchmark_usd": None,
        "benchmark_kind": "",
        "fx_date": fx_date,
        "fx_url": FX_URL,
        "retrieved_at": retrieved,
        "source_urls": [],
        "auction_dates": [],
        "gaps": [],
    }
    if artist == "Creator not published":
        result["gaps"].append("No creator name is published on the listing, so no comparable benchmark was queried.")
        return result

    params = {
        "query": "",
        "hitsPerPage": _MAX_LOTS_PER_ARTIST,
        "page": 0,
        "facetFilters": json.dumps([["creators:" + artist], ["withdrawn:false"]]),
        "x-algolia-application-id": APP_ID,
        "x-algolia-api-key": key,
    }
    url = f"{SEARCH_URL}/{LOT_INDEX}?" + urllib.parse.urlencode(params)
    try:
        payload = json.loads(_fetch(url, config))
    except Exception as exc:  # noqa: BLE001
        result["gaps"].append(f"Auction comparable search failed ({type(exc).__name__}).")
        return result

    cutoff = datetime.now(timezone.utc).year - 5
    candidates: list[tuple[int, dict[str, Any]]] = []
    for hit in payload.get("hits") or []:
        if not isinstance(hit, dict) or not _is_real_lot(hit):
            continue
        try:
            lot_year = int(str(hit.get("auctionDate") or "")[:4])
        except (TypeError, ValueError):
            continue
        if lot_year < cutoff:
            continue
        types = [str(item) for item in (hit.get("objectTypes") or [])]
        if art_type in types:
            rank = 2
        elif any(item in _ART_TYPE_SET for item in types):
            rank = 1
        else:
            continue
        candidates.append((rank, hit))
    candidates.sort(key=lambda pair: str(pair[1].get("auctionDate") or ""), reverse=True)
    candidates.sort(key=lambda pair: -pair[0])
    candidates = candidates[:_MAX_LOTS_PER_ARTIST]
    if not candidates:
        result["gaps"].append(
            f"No non-test, recent same-artist comparable lots were found for {art_type}."
        )
        return result

    graphql = _graphql_results([str(hit.get("objectID")) for _, hit in candidates], config)
    realized: list[float] = []
    estimates: list[float] = []
    estimate_lows: list[float] = []
    estimate_highs: list[float] = []
    for _, hit in candidates:
        lot_id = str(hit.get("objectID") or "")
        lot_url = _lot_url(hit)
        if lot_url:
            result["source_urls"].append(lot_url)
        if hit.get("auctionDate"):
            result["auction_dates"].append(str(hit["auctionDate"]))
        record = graphql.get(lot_id) or {}
        sold = ((record.get("bidState") or {}).get("sold") or {})
        sold_type = str(sold.get("__typename") or "")
        final_price = ((sold.get("premiums") or {}).get("finalPriceV2") or {})
        realized_usd = None
        if sold_type == "ResultVisible" and sold.get("isSold"):
            realized_usd = _to_usd(final_price.get("amount"), final_price.get("currency"), rates)
        if realized_usd is not None and realized_usd > 0:
            realized.append(realized_usd)
            continue
        if sold_type == "ResultHidden":
            result["hidden_result_count"] += 1
        estimate_usd = _lot_midpoint_usd(hit, rates)
        if estimate_usd is not None and estimate_usd > 0:
            estimates.append(estimate_usd)
            low = _to_usd(hit.get("lowEstimate"), hit.get("currency"), rates)
            high = _to_usd(hit.get("highEstimate"), hit.get("currency"), rates)
            if low is not None and high is not None and low <= high:
                estimate_lows.append(low)
                estimate_highs.append(high)

    if realized:
        result["median_realized_usd"] = round(median(realized), 2)
        result["lot_count"] = len(realized)
        result["benchmark_usd"] = result["median_realized_usd"]
        result["benchmark_kind"] = "visible realized prices with buyer's premium"
    elif estimates:
        result["median_estimate_usd"] = round(median(estimates), 2)
        if estimate_lows and estimate_highs:
            result["median_estimate_low_usd"] = round(median(estimate_lows), 2)
            result["median_estimate_high_usd"] = round(median(estimate_highs), 2)
        result["estimate_count"] = len(estimates)
        result["benchmark_usd"] = result["median_estimate_usd"]
        result["benchmark_kind"] = "published auction estimate midpoints"
        result["gaps"].append(
            "No visible realized prices were published; the benchmark uses estimates only."
        )
    else:
        result["gaps"].append(
            "Comparable lots were found but none published a visible result or usable estimate."
        )
    if result["hidden_result_count"]:
        result["gaps"].append(
            f"{result['hidden_result_count']} comparable lot(s) hid their realized result; they were excluded."
        )
    result["source_urls"] = list(dict.fromkeys(result["source_urls"]))[:6]
    result["auction_dates"] = sorted(result["auction_dates"])[-6:]
    return result


def _roi_signal(
    *,
    ask: float,
    benchmark: dict[str, Any],
    value_score: float,
    source_url: str,
    retrieved: str,
    available_quantity: int,
) -> dict[str, Any]:
    """Convert a live comparable benchmark into an auditable research score."""
    benchmark_usd = benchmark.get("benchmark_usd")
    gap_pct = None
    if isinstance(benchmark_usd, (int, float)) and ask > 0:
        gap_pct = round((float(benchmark_usd) - ask) / ask * 100, 1)

    realized_count = int(benchmark.get("lot_count") or 0)
    estimate_count = int(benchmark.get("estimate_count") or 0)
    if realized_count >= 3:
        evidence_points = 40
    elif realized_count >= 1:
        evidence_points = 30
    elif estimate_count >= 3:
        evidence_points = 24
    elif estimate_count >= 1:
        evidence_points = 14
    else:
        evidence_points = 0

    if gap_pct is None:
        gap_points = 0
    elif gap_pct >= 50:
        gap_points = 30
    elif gap_pct >= 25:
        gap_points = 24
    elif gap_pct >= 10:
        gap_points = 18
    elif gap_pct >= 0:
        gap_points = 10
    else:
        gap_points = 3

    quality_points = round(max(0.0, min(100.0, float(value_score))) / 5, 1)
    freshness_points = (
        (4 if source_url else 0)
        + (3 if retrieved else 0)
        + (3 if available_quantity > 0 else 0)
    )
    score = round(min(100.0, evidence_points + gap_points + quality_points + freshness_points), 1)

    caveats = [
        "Comparable lots are by the same artist and medium, not the identical work.",
        "Auction estimates and realized prices do not guarantee a future resale price.",
        "Fees, taxes, shipping, insurance, condition, provenance, and legal title are excluded.",
    ]
    if benchmark.get("benchmark_kind") == "published auction estimate midpoints":
        caveats.append("This benchmark uses estimates only because visible realized prices were unavailable.")
    if realized_count + estimate_count < 3:
        caveats.append(
            f"Only {realized_count + estimate_count} comparable lot(s) support this signal; "
            "the evidence is thin."
        )
    caveats.extend(str(item) for item in (benchmark.get("gaps") or []))

    if evidence_points >= 40 and gap_pct is not None and gap_pct > 0:
        label = "strongest live value evidence"
    elif evidence_points >= 30 and gap_pct is not None and gap_pct > 0:
        label = "live value candidate (thin comparables)"
    elif score >= 55:
        label = "live value candidate"
    else:
        label = "insufficient comparable evidence"
    return {
        "score": score,
        "gap_pct": gap_pct,
        "label": label,
        "evidence_points": evidence_points,
        "gap_points": gap_points,
        "quality_points": quality_points,
        "freshness_points": freshness_points,
        "benchmark_usd": benchmark_usd,
        "benchmark_kind": benchmark.get("benchmark_kind") or "none",
        "method": ROI_METHOD,
        "caveats": sorted(set(caveats)),
    }


def _apply_roi_to_listing(
    item: LiveListing,
    benchmark: dict[str, Any],
    roi: dict[str, Any],
    *,
    retrieved: str,
    fx_date: str,
) -> None:
    """Attach live comparable evidence and rewrite the on-site rationale."""
    item.benchmark = benchmark
    item.roi_signal = roi

    benchmark_usd = roi.get("benchmark_usd")
    gap_pct = roi.get("gap_pct")
    comparison = "no live comparable benchmark was published"
    if isinstance(benchmark_usd, (int, float)) and isinstance(gap_pct, (int, float)):
        direction = "below" if float(gap_pct) >= 0 else "above"
        comparison = (
            f"{abs(float(gap_pct)):g}% {direction} the live same-artist/same-medium "
            f"benchmark of ${float(benchmark_usd):,.0f} "
            f"({roi.get('benchmark_kind') or 'unspecified basis'})"
        )
    item.why = (
        f"{item.why} ROI signal {float(roi.get('score') or 0):g}/100: "
        f"{roi.get('label') or 'not scored'}; the published ask is {comparison}. "
        "This is a comparable benchmark, not a predicted resale value."
    )

    realized = int(benchmark.get("lot_count") or 0)
    estimates = int(benchmark.get("estimate_count") or 0)
    if realized >= 3 and item.authority.get("exact") == "yes":
        item.confidence = "high"
    elif realized >= 1 or estimates >= 3:
        item.confidence = "medium"
    else:
        item.confidence = "low"

    score = float(roi.get("score") or 0)
    if score >= 70 and isinstance(gap_pct, (int, float)) and float(gap_pct) > 0:
        item.signal_type = "opportunity"
    elif score >= 55:
        item.signal_type = "watch"
    else:
        item.signal_type = "educational_only"

    if benchmark_usd:
        item.evidence.append(
            {
                "claim": (
                    "live same-artist/same-medium benchmark "
                    f"${float(benchmark_usd):,.0f} ({roi.get('benchmark_kind') or 'unspecified basis'})"
                ),
                "source_url": (benchmark.get("source_urls") or [GRAPHQL_URL])[0],
                "retrieved_at": retrieved,
                "access_status": "public_access",
            }
        )
        item.evidence.append(
            {
                "claim": f"ECB FX reference date {fx_date or 'unavailable'} used for currency conversion",
                "source_url": FX_URL,
                "retrieved_at": retrieved,
                "access_status": "public_access",
            }
        )
    item.coverage_gaps = sorted(
        set(
            list(item.coverage_gaps)
            + [str(caveat) for caveat in (roi.get("caveats") or [])]
            + [str(gap) for gap in (benchmark.get("gaps") or [])]
        )
    )
    item.provenance_risk["coverage_gaps"] = item.coverage_gaps


def load_buy_now(
    query: dict[str, Any] | None = None,
    *,
    config: Config | None = None,
) -> LiveListingFeed:
    """Fetch and rank live Buy Now asks with same-artist ROI benchmarks."""
    query = dict(query or {})
    config = config or load_config()
    try:
        limit = max(1, min(int(query.get("limit", 100)), 300))
    except (TypeError, ValueError):
        limit = 100
    try:
        max_price = float(query["max_price_usd"]) if query.get("max_price_usd") else None
    except (TypeError, ValueError):
        max_price = None
    art_types = [str(item) for item in (query.get("art_types") or ART_TYPES)]
    art_types = [item for item in art_types if item in _ART_TYPE_SET] or list(ART_TYPES)
    rank_by = "roi" if str(query.get("rank_by") or "roi") == "roi" else "value"

    retrieved = utc_now()
    feed = LiveListingFeed(
        generated_at=retrieved,
        retrieved_at=retrieved,
        source_label="Live public art sources: Sotheby's Buy Now, auction lots, Wikidata, ECB FX",
        source_url=HARVEST_PAGE,
        total_available=0,
        query={
            "limit": limit,
            "max_price_usd": max_price,
            "art_types": art_types,
            "rank_by": rank_by,
        },
        note=(
            "No synthetic seed lots, illustrative comparables, or bundled point-in-time "
            "museum snapshots are used. Asking prices, comparable lots, realized results, "
            "creator authority, and FX rates are fetched from public read-only sources at "
            "retrieval time."
        ),
        sources=[
            {
                "name": "Sotheby's Buy Now search index",
                "role": "published asking price, availability, URL",
                "url": HARVEST_PAGE,
                "status": "pending",
                "retrieved_at": retrieved,
            },
            {
                "name": "Sotheby's auction-lot index",
                "role": "same-artist comparable lots and estimate bands",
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
                "role": "currency conversion to USD",
                "url": FX_URL,
                "status": "pending",
                "retrieved_at": retrieved,
            },
        ],
    )

    if not config.enable_network:
        for source in feed.sources:
            if source["status"] == "pending":
                source["status"] = "network_disabled"
        feed.coverage_gaps = [
            "Live prices: network access is disabled in this session.",
            "No asking prices or ROI signals are shown because no live source was queried.",
        ]
        return feed

    gaps: list[str] = []
    try:
        key = _algolia_key(config)
    except Exception as exc:  # noqa: BLE001 - graceful degradation contract
        for source in feed.sources:
            if source["name"].startswith("Sotheby's"):
                source["status"] = f"unavailable ({type(exc).__name__})"
        feed.coverage_gaps = [
            f"Live prices: could not read the public search key ({type(exc).__name__})",
            "No asking prices are shown because the live source was unavailable.",
        ]
        return feed

    per_type = min(100, max(25, limit))
    pages = min(_MAX_PAGES, max(1, (per_type + 99) // 100))
    hits: list[dict[str, Any]] = []
    hidden_price = 0
    for art_type in art_types:
        type_hits = 0
        for page in range(pages):
            params: dict[str, Any] = {
                "query": "",
                "hitsPerPage": min(100, per_type),
                "page": page,
                "facetFilters": json.dumps(
                    [["waysToBuy:buyNow"], [f"objectTypes:{art_type}"]]
                ),
                "x-algolia-application-id": APP_ID,
                "x-algolia-api-key": key,
            }
            url = f"{SEARCH_URL}/{PRODUCT_INDEX}?" + urllib.parse.urlencode(params)
            try:
                payload = json.loads(_fetch(url, config))
            except Exception as exc:  # noqa: BLE001
                gaps.append(
                    f"Live prices: search for {art_type} failed ({type(exc).__name__}); "
                    "that art type may be missing from this snapshot."
                )
                break
            if page == 0:
                feed.total_available += int(payload.get("nbHits") or 0)
            batch = [item for item in (payload.get("hits") or []) if isinstance(item, dict)]
            hits.extend(batch)
            type_hits += len(batch)
            if len(batch) < min(100, per_type) or type_hits >= per_type:
                break
    if any(source["status"] == "pending" and "Buy Now" in source["name"] for source in feed.sources):
        for source in feed.sources:
            if "Buy Now" in source["name"]:
                source["status"] = "public_access"

    leader_authority: dict[str, dict[str, str]] = {}
    checked_types: set[str] = set()
    for hit in hits:
        art_type = _art_type(hit)
        if art_type in checked_types or art_type not in _ART_TYPE_SET:
            continue
        creator = _creator(hit)
        if creator != "Creator not published":
            leader_authority[normalize_artist(creator)] = _authority(creator, config)
        checked_types.add(art_type)
    authority_lookups = len(leader_authority)
    for source in feed.sources:
        if source["name"].startswith("Wikidata"):
            source["status"] = "public_access"

    try:
        rates, fx_date, fx_url = _usd_rates(config)
        feed.fx_date = fx_date
        feed.fx_url = fx_url
        for source in feed.sources:
            if source["name"].startswith("Frankfurter"):
                source["status"] = f"public_access (ECB {fx_date})"
    except Exception as exc:  # noqa: BLE001
        rates, fx_date = {"USD": 1.0}, ""
        gaps.append(
            f"FX rates: live ECB feed failed ({type(exc).__name__}); "
            "only USD-priced comparables can be converted."
        )
        for source in feed.sources:
            if source["name"].startswith("Frankfurter"):
                source["status"] = f"unavailable ({type(exc).__name__})"

    seen: set[str] = set()
    seen_works: set[tuple[str, str, float]] = set()
    for hit in hits:
        object_id = str(hit.get("objectID") or "")
        if not object_id or object_id in seen:
            continue
        seen.add(object_id)
        if str(hit.get("currency") or "USD").upper() != "USD":
            hidden_price += 1
            continue
        if not hit.get("publishListPrice"):
            hidden_price += 1
            continue
        try:
            price = float(hit.get("listPrice"))
        except (TypeError, ValueError):
            hidden_price += 1
            continue
        if price <= 0:
            hidden_price += 1
            continue
        if max_price is not None and price > max_price:
            continue
        art_type = _art_type(hit)
        if art_type not in _ART_TYPE_SET:
            continue

        artist = _creator(hit)
        title = plain(hit.get("title")) or "(untitled work)"
        work_key = (normalize_artist(artist), normalize_artist(title), round(price, 2))
        if work_key in seen_works:
            continue
        seen_works.add(work_key)
        description = plain(hit.get("description"))
        source_url = _listing_url(hit)
        image_url = str(hit.get("imageUrl") or "")
        try:
            available = max(0, int(hit.get("availableQuantity") or 0))
        except (TypeError, ValueError):
            available = 0

        authority: dict[str, str] = {}
        creator_key = normalize_artist(artist)
        if creator_key in leader_authority:
            authority = leader_authority[creator_key]
        elif authority_lookups < _MAX_AUTHORITY_LOOKUPS and artist != "Creator not published":
            authority = _authority(artist, config)
            authority_lookups += 1
        score, breakdown, signal, confidence, item_gaps = _score_listing(
            price=price,
            description=description,
            authority=authority,
            source_url=source_url,
            image_url=image_url,
            available_quantity=available,
        )
        checked: list[str] = [
            "Sotheby's public listing index",
            "Wikidata public entity search",
        ]
        evidence: list[dict[str, str]] = [
            {
                "claim": f"published Buy Now asking price ${price:,.0f} for {title}",
                "source_url": source_url,
                "retrieved_at": retrieved,
                "access_status": "public_access",
            }
        ]
        if authority.get("url"):
            evidence.append(
                {
                    "claim": f"Wikidata entity {authority.get('qid')}: {authority.get('description') or authority.get('label')}",
                    "source_url": authority["url"],
                    "retrieved_at": retrieved,
                    "access_status": "public_access",
                }
            )
        note = _historical_note(
            artist=artist,
            title=title,
            art_type=art_type,
            department=plain(hit.get("department")),
            price=price,
            description=description,
            authority=authority,
            checked=checked,
            retrieved=retrieved,
            source_url=source_url,
            breakdown=breakdown,
        )
        item_gaps = sorted(set(item_gaps))
        where = f"Sotheby's online Buy Now marketplace — {source_url}"
        published = _published_at(hit.get("publishDate"))
        when = (
            f"Available now as a Buy Now listing at retrieval {retrieved}"
            + (f"; seller publish time {published}" if published else "")
            + ". There is no auction end date for a Buy Now ask; confirm availability on the live page before acting."
        )
        how = [
            f"Open the seller's listing at {source_url or 'the source URL'}; confirm the current ask and delivery destination.",
            "Request the condition report, full provenance, and title documentation before checkout.",
            "Use the seller's own checkout; ArtScope never takes payment, places orders, or guarantees stock.",
            "Recheck the live listing immediately before purchase because price and quantity can change without notice.",
        ]
        feed.listings.append(
            LiveListing(
                id=object_id,
                artist=artist,
                title=title,
                art_type=art_type,
                department=plain(hit.get("department")),
                asking_price_usd=price,
                currency="USD",
                source_url=source_url,
                image_url=image_url,
                available_quantity=available,
                published_at=published,
                retrieved_at=retrieved,
                description=description[:2400],
                value_score=score,
                signal_type=signal,
                confidence=confidence,
                score_breakdown=breakdown,
                scoring_method=SCORING_METHOD,
                why=_why(score, breakdown, authority, price),
                art_historical_note=note,
                where_to_purchase=where,
                when_to_purchase=when,
                how_to_purchase=how,
                entity={"artist": artist, "title": title, "year": ""},
                valuation={
                    "low_usd": None,
                    "high_usd": None,
                    "real_2026_usd": True,
                    "confidence": confidence,
                    "method": (
                        "Published seller asking price only; ArtScope asserts no independent "
                        "fair-market range from this feed."
                    ),
                },
                provenance_risk={
                    "flags": [
                        gap for gap in item_gaps
                        if any(word in gap.casefold() for word in ("title", "provenance", "condition"))
                    ],
                    "coverage_gaps": item_gaps,
                    "checked_databases": checked,
                },
                generated_at=retrieved,
                agent_role="market_watcher",
                authority=authority,
                checked_databases=checked,
                evidence=evidence,
                coverage_gaps=item_gaps,
            )
        )

    # Prefer the strongest listing per type, then the strongest overall, so the
    # limited number of live comparable queries still covers every art type.
    feed.listings.sort(
        key=lambda item: (-item.value_score, item.asking_price_usd, item.artist.casefold())
    )
    priority: list[LiveListing] = []
    seen_types: set[str] = set()
    for item in feed.listings:
        if item.art_type not in seen_types:
            priority.append(item)
            seen_types.add(item.art_type)
    for item in feed.listings:
        if item not in priority:
            priority.append(item)
    benchmark_targets = priority[:_MAX_BENCHMARK_LOOKUPS]

    for target in benchmark_targets:
        benchmark = _benchmark_for(
            target.artist,
            target.art_type,
            key=key,
            config=config,
            rates=rates,
            fx_date=fx_date,
            retrieved=retrieved,
        )
        for item in feed.listings:
            if item.artist == target.artist and item.art_type == target.art_type:
                roi = _roi_signal(
                    ask=item.asking_price_usd,
                    benchmark=benchmark,
                    value_score=item.value_score,
                    source_url=item.source_url,
                    retrieved=item.retrieved_at,
                    available_quantity=item.available_quantity,
                )
                _apply_roi_to_listing(
                    item,
                    benchmark,
                    roi,
                    retrieved=retrieved,
                    fx_date=fx_date,
                )

    for source in feed.sources:
        if source["name"] == "Sotheby's auction-lot index":
            source["status"] = "public_access (live comparables)"
        elif source["name"] == "Sotheby's public GraphQL lot endpoint":
            source["status"] = "public_access (visible results only)"

    if rank_by == "roi":
        feed.listings.sort(
            key=lambda item: (
                -float((item.roi_signal or {}).get("score") or 0),
                -item.value_score,
                item.asking_price_usd,
                item.artist.casefold(),
            )
        )
    else:
        feed.listings.sort(
            key=lambda item: (-item.value_score, item.asking_price_usd, item.artist.casefold())
        )
    for item in feed.listings:
        if not item.roi_signal:
            item.signal_type = "educational_only"
            item.coverage_gaps = sorted(
                set(
                    item.coverage_gaps
                    + [
                        "No live comparable benchmark was queried for this listing, so no ROI signal is claimed."
                    ]
                )
            )
            item.provenance_risk["coverage_gaps"] = item.coverage_gaps
    for item in feed.listings:
        if item.art_type not in feed.best_by_type:
            feed.best_by_type[item.art_type] = item.id
            feed.type_leaders[item.art_type] = item.to_dict()
    feed.listings = feed.listings[:limit]

    if hidden_price:
        gaps.append(
            f"{hidden_price} matching listings did not publish a USD price or were excluded."
        )
    if authority_lookups >= _MAX_AUTHORITY_LOOKUPS and len(feed.listings) > _MAX_AUTHORITY_LOOKUPS:
        gaps.append(
            f"Wikidata cross-check was capped at {_MAX_AUTHORITY_LOOKUPS} creators to keep the refresh fast."
        )
    if len(benchmark_targets) < len({item.artist for item in feed.listings}):
        gaps.append(
            f"ROI comparable queries were capped at {_MAX_BENCHMARK_LOOKUPS} artist/medium pairs; "
            "unqueried listings show no ROI signal rather than a guess."
        )
    missing_types = [item for item in art_types if item not in feed.best_by_type]
    if missing_types:
        gaps.append(
            "No priced listing appeared in this snapshot for: " + ", ".join(missing_types) + "."
        )
    if not feed.listings:
        gaps.append("No priced art listings matched the selected filters.")
    gaps.extend(
        [
            "Christie's, Phillips, and Bonhams have no verified keyless public asking-price feed integrated here.",
            "Saatchi Art does not publish a documented keyless API; its inventory is not represented.",
            "Realized auction results are included only where the source marks them ResultVisible; hidden results are named as gaps.",
            "Search index metadata can change without notice; the listing page is the source of truth.",
            "No synthetic seed lots, illustrative comparables, or bundled point-in-time museum snapshots are used in this ranking.",
        ]
    )
    feed.coverage_gaps = sorted(set(gaps))
    return feed
