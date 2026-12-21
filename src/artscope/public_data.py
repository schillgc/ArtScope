"""Read-only access to bundled public-record snapshots.

The snapshots are fetched by ``scripts/fetch_public_data.py`` from free,
keyless sources (Art Institute of Chicago, The Met, Wikidata, with Getty
ULAN/AAT identifiers captured from Met authority links). They are bundled so
the pipeline can cite real public records while running fully offline.

No price claims are derived here. Provenance text from a museum is reported as
a recorded narrative requiring review, never as clean title.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from artscope.evidence import utc_now
from artscope.normalize import normalize_artist
from artscope.paths import data_dir

_SNAPSHOT_FILES = {
    "sources": "sources.json",
    "artworks": "artic_artworks.json",
    "objects": "met_objects.json",
    "entities": "wikidata_entities.json",
}


def _snapshot_dir() -> Path:
    candidate = data_dir() / "public"
    if candidate.is_dir():
        return candidate
    return Path(__file__).resolve().parent / "_data" / "public"


def _read(name: str) -> Any:
    path = _snapshot_dir() / name
    if not path.is_file():
        return {} if name == "sources.json" else []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {} if name == "sources.json" else []


@lru_cache(maxsize=1)
def load_snapshot() -> dict[str, Any]:
    """Load all bundled public-record snapshots once per process."""
    sources = _read(_SNAPSHOT_FILES["sources"])
    return {
        "sources": sources if isinstance(sources, dict) else {},
        "artworks": [r for r in _read(_SNAPSHOT_FILES["artworks"]) if isinstance(r, dict)],
        "objects": [r for r in _read(_SNAPSHOT_FILES["objects"]) if isinstance(r, dict)],
        "entities": [r for r in _read(_SNAPSHOT_FILES["entities"]) if isinstance(r, dict)],
    }


def source_catalog() -> list[dict[str, Any]]:
    """Describe each public source with its license and record count."""
    rows = (load_snapshot()["sources"].get("sources") or [])
    return [dict(row) for row in rows if isinstance(row, dict)]


def collection_gaps() -> list[str]:
    """Return named gaps recorded when the snapshots were fetched."""
    return [str(gap) for gap in (load_snapshot()["sources"].get("gaps") or [])]


def records_for(artist: str) -> dict[str, list[dict[str, Any]]]:
    """Return public records that match an artist, normalized by name."""
    key = normalize_artist(artist)
    snapshot = load_snapshot()
    return {
        "artworks": [
            row for row in snapshot["artworks"]
            if normalize_artist(row.get("artist") or "") == key
        ],
        "objects": [
            row for row in snapshot["objects"]
            if normalize_artist(row.get("artist") or "") == key
        ],
        "entities": [
            row for row in snapshot["entities"]
            if normalize_artist(row.get("artist") or "") == key
        ],
    }


def has_records(artist: str) -> bool:
    return any(records_for(artist).values())


def evidence_for(artist: str, limit: int = 8) -> list[dict[str, str]]:
    """Build citation records for the public records of one artist."""
    records = records_for(artist)
    rows: list[dict[str, str]] = []
    for kind, group in records.items():
        for item in group[:limit]:
            url = str(item.get("source_url") or "")
            if not url:
                continue
            title = str(
                item.get("title")
                or item.get("label")
                or item.get("record_id")
                or kind
            )
            rows.append(
                {
                    "claim": f"public record ({kind}) for {artist}: {title}",
                    "source_url": url,
                    "retrieved_at": str(
                        item.get("retrieved_at") or utc_now()
                    ),
                    "access_status": "public_access",
                }
            )
    return rows[:limit]


def _year(value: str) -> str:
    return value[:4] if value.startswith(("+", "-")) and len(value) >= 5 else value


def facts_paragraph(artist: str) -> str:
    """Compose a short, source-linked paragraph from real public records."""
    records = records_for(artist)
    if not any(records.values()):
        return ""
    retrieved = str(
        (load_snapshot()["sources"].get("retrieved_at") or "")[:10]
    )
    parts = [f"Public-record cross-check (retrieved {retrieved or 'bundled snapshot'}) for {artist}."]

    for entity in records["entities"][:1]:
        movements = ", ".join(entity.get("movement_labels") or []) or "none listed"
        birth = _year(str(entity.get("birth") or ""))
        death = _year(str(entity.get("death") or ""))
        details = f"Wikidata ({entity.get('qid')}) describes this artist as {entity.get('description') or 'an artist'}"
        if birth or death:
            details += f", with life dates {birth or '?'}\u2013{death or '?'}"
        details += f", and lists movement(s): {movements}."
        parts.append(details)

    for artwork in records["artworks"][:2]:
        text = (
            f"The Art Institute of Chicago records {artwork.get('title') or 'an untitled work'} "
            f"({artwork.get('date_display') or 'date unrecorded'}, "
            f"{artwork.get('medium') or 'medium unrecorded'})"
        )
        styles = ", ".join(artwork.get("styles") or [])
        if styles:
            text += f", classified under {styles}"
        text += "."
        parts.append(text)
        provenance = str(artwork.get("provenance_text") or "")
        if provenance:
            parts.append(
                "Its museum-recorded custody narrative reads: "
                + provenance[:600]
                + ("\u2026" if len(provenance) > 600 else "")
                + " This is a free-text record, not a clean-title finding."
            )
        exhibitions = str(artwork.get("exhibition_history") or "")
        if exhibitions:
            parts.append(
                "Recorded exhibition history includes: " + exhibitions[:500]
                + ("\u2026" if len(exhibitions) > 500 else "")
                + "."
            )

    for obj in records["objects"][:2]:
        part = (
            f"The Met records {obj.get('title') or 'an object'} "
            f"({obj.get('object_date') or 'date unrecorded'}, "
            f"{obj.get('medium') or 'medium unrecorded'})"
        )
        ulan = ", ".join(obj.get("getty_ulan_ids") or [])
        if ulan:
            part += f", with Getty ULAN identifier {ulan}"
        part += "."
        parts.append(part)

    return " ".join(parts)


def provenance_chain(artist: str) -> list[dict[str, Any]]:
    """Return museum custody narratives as review-required chain entries."""
    chain: list[dict[str, Any]] = []
    for artwork in records_for(artist)["artworks"]:
        provenance = str(artwork.get("provenance_text") or "")
        if not provenance:
            continue
        chain.append(
            {
                "year": "",
                "event": "Museum-recorded custody narrative (free text; requires review): "
                + provenance[:800],
                "party": "Art Institute of Chicago",
                "documented": False,
                "synthetic": False,
                "source_url": artwork.get("source_url") or "",
            }
        )
    return chain


def artist_gaps(artist: str) -> list[str]:
    """Return collection gaps that mention this artist."""
    needle = artist.casefold()
    return [gap for gap in collection_gaps() if needle in gap.casefold()]


def checked_databases_for(artist: str) -> list[str]:
    """Name the public authorities actually consulted for an artist."""
    records = records_for(artist)
    names: list[str] = []
    if records["artworks"]:
        names.append("Art Institute of Chicago (CC0)")
    if records["objects"]:
        names.append("The Met Open Access (CC0)")
        if any(
            row.get("getty_ulan_ids") or row.get("getty_aat_ids")
            for row in records["objects"]
        ):
            names.append("Getty ULAN/AAT (ODC-By)")
    if records["entities"]:
        names.append("Wikidata (CC0)")
    return names
