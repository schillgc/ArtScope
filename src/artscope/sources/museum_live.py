"""Live keyless public museum API clients (Art Institute of Chicago & The Met).

Both endpoints are approved in ``docs/public-sources.md`` under CC0 Open Access:

* Art Institute of Chicago: ``https://api.artic.edu/api/v1/artworks/search``
* The Met Collection API v1.1: ``https://collectionapi.metmuseum.org/public/collection/v1.1/search``
  and ``/public/collection/v1/objects/{id}``

No price claims are derived from museum metadata. Provenance text is always
returned as an unstructured narrative requiring human review, never clean title.
Uses only the Python standard library and fails closed into named gaps.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from artscope.config import Config, load_config
from artscope.evidence import utc_now
from artscope.sources.base import SourceStatus

ARTIC_SEARCH_URL = "https://api.artic.edu/api/v1/artworks/search"
ARTIC_FIELDS = (
    "id,title,artist_display,date_display,medium_display,"
    "style_titles,provenance_text,exhibition_history,credit_line,image_id"
)
MET_SEARCH_URL = "https://collectionapi.metmuseum.org/public/collection/v1.1/search"
MET_OBJECT_URL = "https://collectionapi.metmuseum.org/public/collection/v1/objects"
CC0_LICENSE = "CC0 1.0 Public Domain"


def _fetch_json(url: str, config: Config) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": config.user_agent,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=config.request_timeout) as resp:
        status = getattr(resp, "status", 200)
        if status != 200:
            raise urllib.error.HTTPError(url, status, f"HTTP {status}", resp.headers, None)
        return json.loads(resp.read().decode("utf-8"))


def parse_artic_payload(
    payload: dict[str, Any],
    retrieved_at: str | None = None,
) -> list[dict[str, Any]]:
    """Normalize Art Institute of Chicago search results into citation-ready records."""
    stamp = retrieved_at or utc_now()
    iiif = str(((payload.get("config") or {}).get("iiif_url")) or "https://www.artic.edu/iiif/2")
    records: list[dict[str, Any]] = []
    for item in payload.get("data") or []:
        if not isinstance(item, dict) or item.get("id") is None:
            continue
        artwork_id = item["id"]
        image_id = item.get("image_id")
        records.append({
            "id": f"artic-{artwork_id}",
            "source": "Art Institute of Chicago",
            "title": str(item.get("title") or "Untitled"),
            "artist_display": str(item.get("artist_display") or ""),
            "date_display": str(item.get("date_display") or ""),
            "medium": str(item.get("medium_display") or ""),
            "styles": [str(s) for s in (item.get("style_titles") or []) if s],
            "provenance_text": str(item.get("provenance_text") or "").strip(),
            "exhibition_history": str(item.get("exhibition_history") or "").strip(),
            "credit_line": str(item.get("credit_line") or "").strip(),
            "image_url": f"{iiif}/{image_id}/full/843,/0/default.jpg" if image_id else "",
            "source_url": f"https://www.artic.edu/artworks/{artwork_id}",
            "retrieved_at": stamp,
            "license": CC0_LICENSE,
            "access_status": SourceStatus.PUBLIC_ACCESS.value,
        })
    return records


def parse_met_object(
    obj: dict[str, Any],
    retrieved_at: str | None = None,
) -> dict[str, Any] | None:
    """Normalize a single Met Open Access object payload."""
    if not isinstance(obj, dict) or obj.get("objectID") is None:
        return None
    object_id = obj["objectID"]
    constituents = obj.get("constituents") or []
    ulan_ids: list[str] = []
    wikidata_urls: list[str] = []
    for person in constituents:
        if not isinstance(person, dict):
            continue
        ulan = str(person.get("constituentULAN_URL") or "").strip()
        if ulan:
            ulan_ids.append(ulan)
        wiki = str(person.get("constituentWikidata_URL") or "").strip()
        if wiki:
            wikidata_urls.append(wiki)
    aat_urls = [
        str(tag.get("AAT_URL") or "").strip()
        for tag in (obj.get("tags") or [])
        if isinstance(tag, dict) and tag.get("AAT_URL")
    ]
    return {
        "id": f"met-{object_id}",
        "source": "The Metropolitan Museum of Art",
        "title": str(obj.get("title") or "Untitled"),
        "artist_display": str(obj.get("artistDisplayName") or ""),
        "date_display": str(obj.get("objectDate") or ""),
        "medium": str(obj.get("medium") or ""),
        "department": str(obj.get("department") or ""),
        "credit_line": str(obj.get("creditLine") or ""),
        "is_public_domain": bool(obj.get("isPublicDomain")),
        "image_url": str(obj.get("primaryImageSmall") or obj.get("primaryImage") or ""),
        "getty_ulan_urls": sorted(set(ulan_ids)),
        "getty_aat_urls": sorted(set(aat_urls)),
        "wikidata_urls": sorted(set(wikidata_urls)),
        "source_url": str(obj.get("objectURL") or f"https://www.metmuseum.org/art/collection/search/{object_id}"),
        "retrieved_at": retrieved_at or utc_now(),
        "license": CC0_LICENSE,
        "access_status": SourceStatus.PUBLIC_ACCESS.value,
    }


def search_artic(
    artist: str,
    limit: int = 5,
    config: Config | None = None,
) -> dict[str, Any]:
    cfg = config or load_config()
    term = (artist or "").strip()
    retrieved = utc_now()
    if not term:
        return {"source": "artic", "records": [], "gaps": ["artic: empty query"], "retrieved_at": retrieved}
    if not cfg.enable_network:
        return {"source": "artic", "records": [], "gaps": ["artic: network disabled by configuration"], "retrieved_at": retrieved}
    safe_limit = max(1, min(int(limit), 20))
    params = urllib.parse.urlencode({"q": term, "limit": safe_limit, "fields": ARTIC_FIELDS})
    try:
        payload = _fetch_json(f"{ARTIC_SEARCH_URL}?{params}", cfg)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return {"source": "artic", "records": [], "gaps": [f"artic: request failed ({type(exc).__name__})"], "retrieved_at": retrieved}
    records = parse_artic_payload(payload, retrieved_at=retrieved)
    gaps = [] if records else [f"artic: no records returned for {term!r}"]
    return {"source": "artic", "records": records, "gaps": gaps, "retrieved_at": retrieved}


def search_met(
    artist: str,
    limit: int = 5,
    config: Config | None = None,
) -> dict[str, Any]:
    cfg = config or load_config()
    term = (artist or "").strip()
    retrieved = utc_now()
    if not term:
        return {"source": "met", "records": [], "gaps": ["met: empty query"], "retrieved_at": retrieved}
    if not cfg.enable_network:
        return {"source": "met", "records": [], "gaps": ["met: network disabled by configuration"], "retrieved_at": retrieved}
    safe_limit = max(1, min(int(limit), 10))
    params = urllib.parse.urlencode({"q": term, "artistOrCulture": "true"})
    try:
        listing = _fetch_json(f"{MET_SEARCH_URL}?{params}", cfg)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return {"source": "met", "records": [], "gaps": [f"met: search failed ({type(exc).__name__})"], "retrieved_at": retrieved}
    object_ids = [int(i) for i in (listing.get("objectIDs") or []) if isinstance(i, (int, str)) and str(i).isdigit()]
    records: list[dict[str, Any]] = []
    gaps: list[str] = []
    for object_id in object_ids[:safe_limit]:
        try:
            raw = _fetch_json(f"{MET_OBJECT_URL}/{object_id}", cfg)
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            gaps.append(f"met: object {object_id} failed ({type(exc).__name__})")
            continue
        parsed = parse_met_object(raw, retrieved_at=retrieved)
        if parsed is not None:
            records.append(parsed)
    if not records and not gaps:
        gaps.append(f"met: no records returned for {term!r}")
    return {"source": "met", "records": records, "gaps": gaps, "retrieved_at": retrieved}


def search_museums(
    artist: str,
    limit: int = 5,
    config: Config | None = None,
) -> dict[str, Any]:
    """Query both Art Institute of Chicago and The Met Open Access v1.1."""
    cfg = config or load_config()
    artic = search_artic(artist, limit=limit, config=cfg)
    met = search_met(artist, limit=limit, config=cfg)
    return {
        "artist": (artist or "").strip(),
        "retrieved_at": utc_now(),
        "records": [*artic["records"], *met["records"]],
        "counts": {
            "artic": len(artic["records"]),
            "met": len(met["records"]),
        },
        "gaps": [*artic["gaps"], *met["gaps"]],
        "note": (
            "Museum metadata is CC0 open access. No price claims are derived "
            "here; provenance_text is unstructured and requires human review."
        ),
    }
