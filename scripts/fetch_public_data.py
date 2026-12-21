"""Fetch free, keyless public art records into bundled snapshots.

ArtScope's core stays dependency-free: this refresher uses only the standard
library. Sources are chosen for open licenses and stable JSON endpoints:

* Art Institute of Chicago API ....... CC0 metadata, provenance/exhibition text
* The Met Collection API (v1.1) ...... CC0 open-access object records
* Wikidata entity/search API ......... CC0 structured artist facts
* Getty ULAN/AAT identifiers ......... captured from Met authority links (ODC-By)

Nothing here is a price feed. Auction realized prices remain best-effort and
are reported as coverage gaps when no open source is available.

Usage (from the ``artscope/`` directory)::

    python scripts/fetch_public_data.py --limit 8
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from artscope.paths import data_dir  # noqa: E402

USER_AGENT = "ArtScope/0.1 (local-first research tool; public open data refresh)"
PAUSE_SECONDS = 0.2

AIC_SEARCH = "https://api.artic.edu/api/v1/artworks/search"
AIC_FIELDS = ",".join(
    [
        "id",
        "title",
        "artist_display",
        "artist_title",
        "date_display",
        "medium_display",
        "dimensions",
        "credit_line",
        "is_public_domain",
        "image_id",
        "style_titles",
        "classification_titles",
        "subject_titles",
        "term_titles",
        "provenance_text",
        "exhibition_history",
        "api_link",
        "artwork_type_title",
        "place_of_origin",
    ]
)
MET_SEARCH = "https://collectionapi.metmuseum.org/public/collection/v1.1/search"
MET_OBJECT = "https://collectionapi.metmuseum.org/public/collection/v1/objects"
WIKI_API = "https://www.wikidata.org/w/api.php"
WIKI_ENTITY = "https://www.wikidata.org/wiki/Special:EntityData/{qid}.json"

_TAG = re.compile(r"<[^>]+>")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def plain(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(_TAG.sub(" ", html.unescape(str(value))).split())


def fetch_json(url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    target = url + ("?" + urllib.parse.urlencode(params) if params else "")
    request = urllib.request.Request(target, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=45) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected a JSON object from {target}")
    time.sleep(PAUSE_SECONDS)
    return payload


def load_artists(path: Path) -> list[str]:
    if not path.is_file():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    seen: set[str] = set()
    artists: list[str] = []
    for item in raw if isinstance(raw, list) else []:
        name = plain((item or {}).get("name") if isinstance(item, dict) else "")
        key = name.casefold()
        if name and key not in seen:
            seen.add(key)
            artists.append(name)
    return artists


def fetch_artic(artist: str, limit: int, retrieved: str) -> tuple[list[dict], list[str]]:
    try:
        result = fetch_json(
            AIC_SEARCH,
            {"q": f'"{artist}"', "fields": AIC_FIELDS, "limit": limit},
        )
    except Exception as exc:  # noqa: BLE001 - record a gap, keep going
        return [], [f"artic: {artist}: {type(exc).__name__}: {exc}"]
    rows: list[dict] = []
    for item in result.get("data") or []:
        if not isinstance(item, dict):
            continue
        if plain(item.get("artist_title")).casefold() != artist.casefold():
            continue
        object_id = str(item.get("id") or "")
        image_id = item.get("image_id")
        rows.append(
            {
                "source": "artic",
                "artist": artist,
                "record_id": object_id,
                "title": plain(item.get("title")),
                "date_display": plain(item.get("date_display")),
                "medium": plain(item.get("medium_display")),
                "dimensions": plain(item.get("dimensions")),
                "credit_line": plain(item.get("credit_line")),
                "is_public_domain": bool(item.get("is_public_domain")),
                "styles": [plain(v) for v in (item.get("style_titles") or [])],
                "classifications": [
                    plain(v) for v in (item.get("classification_titles") or [])
                ],
                "subjects": [plain(v) for v in (item.get("subject_titles") or [])],
                "provenance_text": plain(item.get("provenance_text"))[:6000],
                "exhibition_history": plain(item.get("exhibition_history"))[:6000],
                "image_url": (
                    f"https://www.artic.edu/iiif/2/{image_id}/full/843,/0/default.jpg"
                    if image_id
                    else None
                ),
                "source_url": f"https://www.artic.edu/artworks/{object_id}",
                "api_url": plain(item.get("api_link")),
                "license": "CC0 1.0 (Art Institute of Chicago metadata)",
                "retrieved_at": retrieved,
            }
        )
    gaps = (
        [f"artic: no artwork records matched {artist!r}"]
        if not rows
        else []
    )
    return rows, gaps


def fetch_met(artist: str, limit: int, retrieved: str) -> tuple[list[dict], list[str]]:
    try:
        search = fetch_json(MET_SEARCH, {"q": artist, "limit": limit})
    except Exception as exc:  # noqa: BLE001
        return [], [f"met: {artist}: {type(exc).__name__}: {exc}"]
    object_ids = [str(v) for v in (search.get("objectIDs") or [])[:limit]]
    if not object_ids:
        return [], [f"met: no object records matched {artist!r}"]

    rows: list[dict] = []
    for object_id in object_ids:
        try:
            item = fetch_json(f"{MET_OBJECT}/{urllib.parse.quote(object_id)}")
        except Exception as exc:  # noqa: BLE001
            rows.append(
                {
                    "source": "met",
                    "artist": artist,
                    "record_id": object_id,
                    "title": "",
                    "error": f"{type(exc).__name__}: {exc}",
                    "retrieved_at": retrieved,
                }
            )
            continue
        creator = plain(item.get("artistDisplayName"))
        if creator and creator.casefold() != artist.casefold():
            continue
        constituents = item.get("constituents") or []
        ulan_urls = [
            plain(c.get("constituentULAN_URL"))
            for c in constituents
            if isinstance(c, dict) and c.get("constituentULAN_URL")
        ]
        wikidata_urls = [
            plain(c.get("constituentWikidata_URL"))
            for c in constituents
            if isinstance(c, dict) and c.get("constituentWikidata_URL")
        ]
        tags = [
            {
                "term": plain(t.get("term")),
                "aat_url": plain(t.get("AAT_URL")),
                "wikidata_url": plain(t.get("Wikidata_URL")),
            }
            for t in (item.get("tags") or [])
            if isinstance(t, dict) and t.get("term")
        ]
        rows.append(
            {
                "source": "met",
                "artist": artist,
                "record_id": object_id,
                "title": plain(item.get("title")),
                "object_date": plain(item.get("objectDate")),
                "medium": plain(item.get("medium")),
                "dimensions": plain(item.get("dimensions")),
                "classification": plain(item.get("classification")),
                "department": plain(item.get("department")),
                "credit_line": plain(item.get("creditLine")),
                "is_public_domain": bool(item.get("isPublicDomain")),
                "primary_image": plain(item.get("primaryImageSmall")),
                "tags": tags[:20],
                "getty_ulan_ids": [u.rstrip("/").split("/")[-1] for u in ulan_urls],
                "getty_aat_ids": [
                    t["aat_url"].rstrip("/").split("/")[-1]
                    for t in tags
                    if t.get("aat_url")
                ],
                "wikidata_urls": wikidata_urls,
                "source_url": plain(item.get("objectURL")),
                "api_url": f"{MET_OBJECT}/{object_id}",
                "license": "CC0 (The Met Open Access)",
                "retrieved_at": retrieved,
            }
        )
    gaps = [] if rows else [f"met: no usable object records matched {artist!r}"]
    return rows, gaps


def _claims(entity: dict[str, Any], prop: str) -> list[str]:
    values: list[str] = []
    for claim in ((entity.get("claims") or {}).get(prop) or []):
        try:
            value = (claim["mainsnak"]["datavalue"]["value"])
        except (KeyError, TypeError):
            continue
        if isinstance(value, dict):
            value = value.get("id") or value.get("time") or value.get("text")
        if value is not None:
            values.append(str(value))
    return values


def fetch_wikidata(artist: str, retrieved: str) -> tuple[list[dict], list[str]]:
    try:
        found = fetch_json(
            WIKI_API,
            {
                "action": "wbsearchentities",
                "search": artist,
                "language": "en",
                "format": "json",
                "limit": 5,
            },
        )
    except Exception as exc:  # noqa: BLE001
        return [], [f"wikidata: {artist}: {type(exc).__name__}: {exc}"]
    qid = ""
    for hit in found.get("search") or []:
        if plain(hit.get("label")).casefold() == artist.casefold():
            qid = plain(hit.get("id"))
            break
    if not qid:
        return [], [f"wikidata: no exact entity match for {artist!r}"]
    try:
        payload = fetch_json(WIKI_ENTITY.format(qid=qid))
    except Exception as exc:  # noqa: BLE001
        return [], [f"wikidata: {qid}: {type(exc).__name__}: {exc}"]
    entity = ((payload.get("entities") or {}).get(qid) or {})
    sitelinks = entity.get("sitelinks") or {}
    label = plain(((entity.get("labels") or {}).get("en") or {}).get("value"))
    description = plain(
        ((entity.get("descriptions") or {}).get("en") or {}).get("value")
    )
    rows = [
        {
            "source": "wikidata",
            "artist": artist,
            "qid": qid,
            "label": label or artist,
            "description": description,
            "birth": next(iter(_claims(entity, "P569")), ""),
            "death": next(iter(_claims(entity, "P570")), ""),
            "movement_qids": _claims(entity, "P135"),
            "influenced_by_qids": _claims(entity, "P737"),
            "country_qids": _claims(entity, "P27"),
            "image_url": next(iter(_claims(entity, "P18")), ""),
            "wikipedia_url": plain(
                (sitelinks.get("enwiki") or {}).get("url")
            ),
            "source_url": f"https://www.wikidata.org/wiki/{qid}",
            "license": "CC0 (Wikidata)",
            "retrieved_at": retrieved,
        }
    ]
    return rows, []


def resolve_qid_labels(entities: list[dict[str, Any]]) -> dict[str, str]:
    qids: set[str] = set()
    for entity in entities:
        for key in ("movement_qids", "influenced_by_qids", "country_qids"):
            qids.update(entity.get(key) or [])
    labels: dict[str, str] = {}
    ordered = sorted(qids)
    for start in range(0, len(ordered), 50):
        chunk = ordered[start : start + 50]
        try:
            payload = fetch_json(
                WIKI_API,
                {
                    "action": "wbgetentities",
                    "ids": "|".join(chunk),
                    "props": "labels",
                    "languages": "en",
                    "format": "json",
                },
            )
        except Exception:  # noqa: BLE001 - labels are optional enrichment
            continue
        for qid, data in (payload.get("entities") or {}).items():
            label = plain(((data or {}).get("labels") or {}).get("en", {}).get("value"))
            if label:
                labels[str(qid)] = label
    return labels


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=8, help="records per artist/source")
    parser.add_argument("--out", type=Path, default=None, help="output directory")
    parser.add_argument("--artists", default="", help="optional comma-separated artists")
    args = parser.parse_args()

    retrieved = utc_now()
    out = args.out or (data_dir() / "public")
    out.mkdir(parents=True, exist_ok=True)
    artists = (
        [name.strip() for name in args.artists.split(",") if name.strip()]
        if args.artists
        else load_artists(data_dir() / "sample_artists.json")
    )
    if not artists:
        print("no artists to fetch", file=sys.stderr)
        return 1

    artic_rows: list[dict] = []
    met_rows: list[dict] = []
    wiki_rows: list[dict] = []
    gaps: list[str] = []
    for artist in artists:
        print(f"fetching {artist}", file=sys.stderr)
        rows, notes = fetch_artic(artist, args.limit, retrieved)
        artic_rows.extend(rows)
        gaps.extend(notes)
        rows, notes = fetch_met(artist, args.limit, retrieved)
        met_rows.extend(rows)
        gaps.extend(notes)
        rows, notes = fetch_wikidata(artist, retrieved)
        wiki_rows.extend(rows)
        gaps.extend(notes)

    labels = resolve_qid_labels(wiki_rows)
    for entity in wiki_rows:
        for key, target in (
            ("movement_qids", "movement_labels"),
            ("influenced_by_qids", "influenced_by_labels"),
            ("country_qids", "country_labels"),
        ):
            entity[target] = [
                labels.get(qid, qid) for qid in (entity.get(key) or [])
            ]

    manifest = {
        "retrieved_at": retrieved,
        "refresher": "scripts/fetch_public_data.py",
        "artists": artists,
        "sources": [
            {
                "name": "artic",
                "label": "Art Institute of Chicago",
                "url": "https://api.artic.edu/api/v1/",
                "license": "CC0 1.0 (metadata)",
                "records": len(artic_rows),
            },
            {
                "name": "met",
                "label": "The Metropolitan Museum of Art",
                "url": "https://collectionapi.metmuseum.org/public/collection/v1.1/",
                "license": "CC0 (Open Access records)",
                "records": len(met_rows),
            },
            {
                "name": "wikidata",
                "label": "Wikidata",
                "url": "https://www.wikidata.org/",
                "license": "CC0",
                "records": len(wiki_rows),
            },
            {
                "name": "getty",
                "label": "Getty Vocabularies (ULAN/AAT identifiers via Met records)",
                "url": "https://vocab.getty.edu/",
                "license": "ODC-By 1.0 (attribution required)",
                "records": sum(len(row.get("getty_ulan_ids") or []) for row in met_rows)
                + sum(len(row.get("getty_aat_ids") or []) for row in met_rows),
            },
        ],
        "gaps": sorted(set(gaps)),
        "note": (
            "No free keyless realized-auction-price API is available; price "
            "comparables remain synthetic seed lots or best-effort adapters."
        ),
    }

    mirror = ROOT / "src" / "artscope" / "_data" / "public"
    mirror.mkdir(parents=True, exist_ok=True)
    for filename, payload in (
        ("sources.json", manifest),
        ("artic_artworks.json", artic_rows),
        ("met_objects.json", met_rows),
        ("wikidata_entities.json", wiki_rows),
    ):
        content = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        for destination in (out / filename, mirror / filename):
            destination.write_text(content, encoding="utf-8")
        print(
            f"wrote {out / filename} "
            f"({len(payload) if isinstance(payload, list) else 'manifest'})"
        )
    if gaps:
        print(f"recorded {len(set(gaps))} coverage gaps", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
