"""Cached data access and actions for the ArtScope Streamlit app.

The core package stays dependency-free. This module is imported only by the UI
and uses Streamlit's caching so repeated reruns do not reread the local database
or run bundles.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

import streamlit as st

from artscope.acquisition import build_radar
from artscope.agents.orchestrator import run_pipeline
from artscope.config import load_config
from artscope.high_end import load_high_end_auctions
from artscope.ledger import export_csv, export_json
from artscope.live_listings import load_buy_now
from artscope.models import Brief
from artscope.paths import data_dir
from artscope.report import render_markdown
from artscope.sources import getty, museum_live
from artscope.sources.registry import build_adapters

_RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


@st.cache_data(show_spinner=False, ttl="5m")
def load_seed_artists() -> list[dict[str, Any]]:
    """Return deduplicated seed artists for quick-pick widgets."""
    path = data_dir() / "sample_artists.json"
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []

    seen: set[str] = set()
    artists: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        key = name.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        artists.append(
            {
                "name": name,
                "movement": str(item.get("movement") or "Unclassified"),
                "tier": int(item.get("tier") or 1),
                "exhibitions": int(item.get("exhibitions_count") or 0),
                "tags": list(item.get("tags") or []),
            }
        )
    return sorted(artists, key=lambda a: a["name"])


@st.cache_data(show_spinner=False, ttl="5m")
def load_run_index(home: str) -> list[dict[str, Any]]:
    """Summarize saved run bundles, newest first."""
    root = Path(home) / "runs"
    if not root.is_dir():
        return []

    summaries: list[dict[str, Any]] = []
    for folder in root.iterdir():
        if not folder.is_dir() or not _RUN_ID_RE.match(folder.name):
            continue
        brief_data: dict[str, Any] = {}
        brief_path = folder / "brief.json"
        if brief_path.is_file():
            try:
                loaded = json.loads(brief_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    brief_data = loaded
            except (OSError, json.JSONDecodeError):
                brief_data = {}

        manifest: dict[str, Any] = {}
        manifest_path = folder / "manifest.json"
        if manifest_path.is_file():
            try:
                loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    manifest = loaded
            except (OSError, json.JSONDecodeError):
                manifest = {}

        signal = (brief_data.get("signals") or [{}])[0]
        if not isinstance(signal, dict):
            signal = {}
        valuation = signal.get("valuation") or {}
        if not isinstance(valuation, dict):
            valuation = {}
        meta = manifest.get("meta") or {}
        if not isinstance(meta, dict):
            meta = {}

        query = brief_data.get("query") or meta.get("query") or {}
        if not isinstance(query, dict):
            query = {}

        summaries.append(
            {
                "run_id": folder.name,
                "artist": str(query.get("artist") or "Unknown artist"),
                "signal_type": str(signal.get("signal_type") or meta.get("signal_type") or "unknown"),
                "confidence": str(valuation.get("confidence") or "unknown"),
                "point_usd": valuation.get("point_usd"),
                "generated_at": str(
                    brief_data.get("generated_at")
                    or manifest.get("created_at")
                    or folder.stat().st_mtime
                ),
                "status": str(meta.get("status") or "unknown"),
                "artifacts": len(manifest.get("artifacts") or []),
                "has_brief": bool(brief_data),
            }
        )

    return sorted(summaries, key=lambda item: str(item["generated_at"]), reverse=True)


@st.cache_data(show_spinner=False, ttl="5m")
def load_run_bundle(home: str, run_id: str) -> dict[str, Any]:
    """Read the JSON artifacts for one run bundle."""
    if not _RUN_ID_RE.match(run_id):
        return {}
    folder = Path(home) / "runs" / run_id
    if not folder.is_dir():
        return {}

    bundle: dict[str, Any] = {"run_id": run_id}
    for name, key in (
        ("brief.json", "brief"),
        ("state.json", "state"),
        ("manifest.json", "manifest"),
        ("lots.json", "lots"),
    ):
        path = folder / name
        if not path.is_file():
            bundle[key] = None
            continue
        try:
            bundle[key] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            bundle[key] = None
    return bundle


@st.cache_data(show_spinner=False, ttl="5m")
def load_graph_snapshot(home: str) -> dict[str, Any]:
    """Read the local SQLite knowledge graph without mutating it."""
    db_path = Path(home) / "artscope.db"
    empty: dict[str, Any] = {"nodes": [], "edges": [], "stats": {"nodes": 0, "edges": 0}}
    if not db_path.is_file():
        return empty

    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        node_rows = conn.execute(
            "SELECT id, type, label, props_json FROM graph_nodes ORDER BY label"
        ).fetchall()
        edge_rows = conn.execute(
            "SELECT src, dst, type, props_json FROM graph_edges ORDER BY type, src, dst"
        ).fetchall()
    except sqlite3.Error:
        return empty
    finally:
        conn.close()

    def parse_props(raw: Any) -> dict[str, Any]:
        try:
            parsed = json.loads(raw or "{}")
        except (TypeError, json.JSONDecodeError):
            return {}
        return parsed if isinstance(parsed, dict) else {}

    nodes = [
        {
            "id": row["id"],
            "type": row["type"],
            "label": row["label"],
            "props": parse_props(row["props_json"]),
        }
        for row in node_rows
    ]
    edges = [
        {
            "src": row["src"],
            "dst": row["dst"],
            "type": row["type"],
            "props": parse_props(row["props_json"]),
        }
        for row in edge_rows
    ]
    return {
        "nodes": nodes,
        "edges": edges,
        "stats": {"nodes": len(nodes), "edges": len(edges)},
    }


@st.cache_data(show_spinner=False, ttl="30s")
def load_ledger_observations(home: str, limit: int = 500) -> list[dict[str, Any]]:
    """Read rolling ledger rows without creating or changing the database."""
    db_path = Path(home) / "artscope.db"
    if not db_path.is_file():
        return []
    try:
        limit = max(1, min(int(limit), 1000))
    except (TypeError, ValueError):
        limit = 500
    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT payload_json FROM opportunity_ledger "
            "ORDER BY observed_at DESC, id DESC LIMIT ?", (limit,)
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    results: list[dict[str, Any]] = []
    for row in rows:
        try:
            payload = json.loads(row["payload_json"])
        except (TypeError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict):
            results.append(payload)
    return results


def ledger_export_csv(observations: list[dict[str, Any]]) -> str:
    """Serialize filtered ledger observations as a flat, audit-friendly CSV."""
    return export_csv(observations)


def ledger_export_json(observations: list[dict[str, Any]]) -> str:
    """Serialize filtered ledger observations as structured JSON."""
    return export_json(observations)


@st.cache_data(show_spinner=False, ttl="5m")
def load_source_status(offline: bool) -> list[dict[str, str]]:
    """Report configured adapters without calling any source."""
    config = load_config()
    config.enable_network = not offline
    rows: list[dict[str, str]] = []
    for adapter in build_adapters(config):
        status = adapter.status()
        rows.append(
            {
                "source": adapter.name,
                "status": getattr(status, "value", str(status)),
                "mode": "offline" if offline else "network enabled",
            }
        )
    return rows


@st.cache_data(show_spinner=False, ttl="5m")
def load_extras_status() -> list[dict[str, str]]:
    """Report optional dependency availability, like `artscope doctor`."""
    modules = {
        "httpx": "net",
        "bs4": "net",
        "pandas": "analytics",
        "numpy": "analytics",
        "statsmodels": "analytics",
        "neo4j": "graph",
        "open_clip": "vision",
        "faiss": "vision",
        "langgraph": "agents",
    }
    rows: list[dict[str, str]] = []
    for module, extra in modules.items():
        try:
            installed = importlib.util.find_spec(module) is not None
        except (ImportError, ValueError):
            installed = False
        rows.append(
            {
                "module": module,
                "extra": extra,
                "status": "installed" if installed else "not installed",
            }
        )
    return rows


def load_app_snapshot(home: str, offline: bool) -> dict[str, Any]:
    """Compose the small set of facts shown across page headers."""
    config = load_config()
    db_exists = (Path(home) / "artscope.db").is_file()
    return {
        "home": str(config.home),
        "db_exists": db_exists,
        "network_enabled": not offline,
        "run_count": len(load_run_index(home)),
        "graph_stats": load_graph_snapshot(home)["stats"],
        "sources": load_source_status(offline),
        "extras": load_extras_status(),
        "artists": load_seed_artists(),
    }


@st.cache_data(show_spinner=False, ttl="5m")
def load_acquisition_radar(
    artist: str = "",
    budget_usd: float | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """Build the offline acquisition radar from bundled public/seed data."""
    query: dict[str, Any] = {"limit": int(limit)}
    artist = str(artist or "").strip()
    if artist:
        query["artist"] = artist
    if budget_usd is not None:
        query["budget_usd"] = float(budget_usd)
    return build_radar(query).to_dict()


@st.cache_data(show_spinner=False, ttl="5m")
def load_live_buy_now(
    limit: int = 60,
    max_price_usd: float | None = None,
    art_types: list[str] | None = None,
    offline: bool = False,
    rank_by: str = "roi",
) -> dict[str, Any]:
    """Fetch live public asks and ROI evidence with source URLs and timestamps.

    Ranking uses only live public sources; bundled seed records and point-in-time
    museum snapshots never contribute. ``offline=True`` returns a named gap
    instead of making a network request. The result is cached for five minutes;
    call ``load_live_buy_now.clear()`` after an explicit refresh button.
    """
    config = load_config()
    config.enable_network = not bool(offline)
    query: dict[str, Any] = {
        "limit": int(limit),
        "art_types": list(art_types or []),
        "rank_by": "roi" if str(rank_by) == "roi" else "value",
    }
    if max_price_usd:
        query["max_price_usd"] = float(max_price_usd)
    return load_buy_now(query, config=config).to_dict()


def initialize_local_data() -> dict[str, int]:
    """Seed the local database and graph from bundled data."""
    from artscope.cli import _load_seed

    config = load_config().ensure()
    return _load_seed(config)


def run_research(
    artist: str,
    window_months: int,
    limit: int,
    offline: bool,
) -> tuple[dict[str, Any], str]:
    """Execute the full ArtScope pipeline and return a serializable brief."""
    config = load_config()
    config.enable_network = not offline
    query = {
        "artist": artist,
        "window_months": int(window_months),
        "limit": int(limit),
    }
    brief, run_id = run_pipeline(config, query)
    return brief.to_dict(), run_id


def brief_to_markdown(brief_payload: dict[str, Any]) -> str:
    """Render a saved brief with the project's canonical report formatter."""
    return render_markdown(Brief.from_dict(brief_payload))


@st.cache_data(show_spinner=False, ttl="30s")
def load_watchlist_entries(home: str) -> list[dict[str, Any]]:
    """Read watchlist entries without creating or modifying the database."""
    db_path = Path(home) / "artscope.db"
    if not db_path.is_file():
        return []
    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT artist_key, artist, max_price_usd, min_drop_pct, note, created_at "
            "FROM watchlist ORDER BY artist COLLATE NOCASE"
        ).fetchall()
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    return [dict(row) for row in rows]


@st.cache_data(show_spinner=False, ttl="5m")
def load_museum_records(artist: str, limit: int = 5, offline: bool = False) -> dict[str, Any]:
    """Fetch live CC0 museum metadata from Art Institute of Chicago and The Met."""
    config = load_config()
    config.enable_network = config.enable_network and not bool(offline)
    return museum_live.search_museums(artist, limit=int(limit), config=config)


@st.cache_data(show_spinner=False, ttl="5m")
def load_getty_records(term: str, vocab: str = "ulan", limit: int = 5, offline: bool = False) -> dict[str, Any]:
    """Fetch live Getty Vocabularies (ULAN/AAT) open linked data records."""
    config = load_config()
    config.enable_network = config.enable_network and not bool(offline)
    return getty.lookup(term, vocab=vocab, limit=int(limit), config=config)


@st.cache_data(show_spinner=False, ttl="5m")
def load_high_end_feed(
    tier: str = "blue_chip",
    min_estimate_usd: float | None = None,
    max_estimate_usd: float | None = None,
    status: str = "all",
    search: str = "",
    art_types: list[str] | None = None,
    limit: int = 25,
    offline: bool = False,
) -> dict[str, Any]:
    """Fetch live high-end, blue-chip ($1M+), and trophy ($10M+) auction lots."""
    config = load_config()
    config.enable_network = config.enable_network and not bool(offline)
    query: dict[str, Any] = {
        "tier": tier,
        "status": status,
        "search": search,
        "art_types": list(art_types or []),
        "limit": int(limit),
    }
    if min_estimate_usd:
        query["min_estimate_usd"] = float(min_estimate_usd)
    if max_estimate_usd:
        query["max_estimate_usd"] = float(max_estimate_usd)
    return load_high_end_auctions(query, config=config).to_dict()
