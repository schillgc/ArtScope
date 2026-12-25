from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Iterable

from artscope.graph.store import GRAPH_SCHEMA

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    query_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'running'
);

CREATE TABLE IF NOT EXISTS lots (
    id TEXT PRIMARY KEY,
    house TEXT, artist TEXT, title TEXT, year TEXT, medium TEXT,
    estimate_low REAL, estimate_high REAL, hammer REAL, currency TEXT,
    sale_date TEXT, sale_title TEXT, lot_number TEXT,
    source_url TEXT, retrieved_at TEXT, access_status TEXT,
    synthetic INTEGER DEFAULT 0, size_cm REAL, unique_work INTEGER DEFAULT 1,
    raw_json TEXT
);

CREATE TABLE IF NOT EXISTS claims (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT, subject TEXT, predicate TEXT, object TEXT,
    status TEXT, attribution TEXT, evidence_url TEXT,
    retrieved_at TEXT, confidence REAL
);

CREATE TABLE IF NOT EXISTS opportunities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT, entity_json TEXT, signal_type TEXT,
    confidence TEXT, payload_json TEXT, created_at TEXT
);

CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT, decision TEXT, note TEXT, created_at TEXT
);

CREATE TABLE IF NOT EXISTS opportunity_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    opportunity_key TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    artist TEXT NOT NULL,
    title TEXT NOT NULL,
    asking_price_usd REAL,
    estimate_low_usd REAL,
    estimate_high_usd REAL,
    liquidity_json TEXT NOT NULL,
    anomaly_flags_json TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    payload_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_opportunity_ledger_key_time
    ON opportunity_ledger(opportunity_key, observed_at DESC);

CREATE TABLE IF NOT EXISTS watchlist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    artist_key TEXT NOT NULL UNIQUE,
    artist TEXT NOT NULL,
    max_price_usd REAL,
    min_drop_pct REAL DEFAULT 10.0,
    note TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS portfolio_holdings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    holding_key TEXT NOT NULL UNIQUE,
    artist TEXT NOT NULL,
    title TEXT NOT NULL,
    year TEXT DEFAULT '',
    medium TEXT DEFAULT '',
    acquisition_date TEXT DEFAULT '',
    acquisition_cost_usd REAL,
    insurance_value_usd REAL,
    provenance_status TEXT DEFAULT 'unverified',
    source_url TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
""" + GRAPH_SCHEMA


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # -- runs -------------------------------------------------------------
    def start_run(self, run_id: str, started_at: str, query: dict[str, Any]) -> None:
        self.conn.execute(
            "INSERT INTO runs (id, started_at, query_json, status) VALUES (?,?,?,?)",
            (run_id, started_at, json.dumps(query, default=str), "running"),
        )
        self.conn.commit()

    def finish_run(self, run_id: str, finished_at: str, status: str = "done") -> None:
        self.conn.execute(
            "UPDATE runs SET finished_at=?, status=? WHERE id=?",
            (finished_at, status, run_id),
        )
        self.conn.commit()

    def list_runs(self, limit: int = 50) -> list[sqlite3.Row]:
        return list(
            self.conn.execute(
                "SELECT * FROM runs ORDER BY started_at DESC LIMIT ?", (limit,)
            )
        )

    def get_run(self, run_id: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()

    # -- lots -------------------------------------------------------------
    def upsert_lot(self, lot: dict[str, Any]) -> None:
        self.conn.execute(
            """
            INSERT OR REPLACE INTO lots
            (id, house, artist, title, year, medium, estimate_low, estimate_high,
             hammer, currency, sale_date, sale_title, lot_number, source_url,
             retrieved_at, access_status, synthetic, size_cm, unique_work, raw_json)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                lot.get("id"), lot.get("house"), lot.get("artist"), lot.get("title"),
                lot.get("year"), lot.get("medium"), lot.get("estimate_low"),
                lot.get("estimate_high"), lot.get("hammer"), lot.get("currency", "USD"),
                lot.get("sale_date"), lot.get("sale_title"), lot.get("lot_number"),
                lot.get("source_url"), lot.get("retrieved_at"),
                lot.get("access_status", "public_access"),
                int(bool(lot.get("synthetic"))), lot.get("size_cm"),
                int(bool(lot.get("unique", True))),
                json.dumps(lot, default=str),
            ),
        )
        self.conn.commit()

    def lots_for_artist(self, artist: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT raw_json FROM lots WHERE lower(artist)=lower(?)", (artist,)
        ).fetchall()
        return [json.loads(r["raw_json"]) for r in rows]

    # -- claims -----------------------------------------------------------
    def add_claims(self, run_id: str, claims: Iterable[dict[str, Any]]) -> None:
        self.conn.executemany(
            """INSERT INTO claims
               (run_id, subject, predicate, object, status, attribution,
                evidence_url, retrieved_at, confidence)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            [
                (
                    run_id, c.get("subject"), c.get("predicate"), c.get("object"),
                    c.get("status", "asserted"), c.get("attribution"),
                    c.get("evidence_url"), c.get("retrieved_at"), c.get("confidence"),
                )
                for c in claims
            ],
        )
        self.conn.commit()

    # -- opportunities ----------------------------------------------------
    def add_opportunity(
        self, run_id: str, entity: dict[str, Any], signal_type: str,
        confidence: str, payload: dict[str, Any], created_at: str,
    ) -> None:
        self.conn.execute(
            """INSERT INTO opportunities
               (run_id, entity_json, signal_type, confidence, payload_json, created_at)
               VALUES (?,?,?,?,?,?)""",
            (run_id, json.dumps(entity, default=str), signal_type, confidence,
             json.dumps(payload, default=str), created_at),
        )
        self.conn.commit()

    # -- reviews ----------------------------------------------------------
    def add_review(self, run_id: str, decision: str, note: str, created_at: str) -> None:
        self.conn.execute(
            "INSERT INTO reviews (run_id, decision, note, created_at) VALUES (?,?,?,?)",
            (run_id, decision, note, created_at),
        )
        self.conn.commit()

    def reviews_for_run(self, run_id: str) -> list[sqlite3.Row]:
        return list(
            self.conn.execute("SELECT * FROM reviews WHERE run_id=? ORDER BY id", (run_id,))
        )

    # -- rolling opportunity ledger -------------------------------------
    def add_ledger_observation(self, observation: dict[str, Any]) -> int:
        cursor = self.conn.execute(
            """INSERT INTO opportunity_ledger
               (opportunity_key, observed_at, artist, title, asking_price_usd,
                estimate_low_usd, estimate_high_usd, liquidity_json,
                anomaly_flags_json, evidence_json, payload_json)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                observation["opportunity_key"], observation["observed_at"],
                observation["artist"], observation["title"],
                observation.get("asking_price_usd"), observation.get("estimate_low_usd"),
                observation.get("estimate_high_usd"),
                json.dumps(observation.get("liquidity") or {}, default=str),
                json.dumps(observation.get("anomaly_flags") or [], default=str),
                json.dumps(observation.get("evidence") or [], default=str),
                json.dumps(observation, default=str),
            ),
        )
        self.conn.commit()
        return int(cursor.lastrowid)

    def list_ledger_observations(
        self, opportunity_key: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 1000))
        if opportunity_key:
            rows = self.conn.execute(
                "SELECT payload_json FROM opportunity_ledger WHERE opportunity_key=? "
                "ORDER BY observed_at DESC, id DESC LIMIT ?",
                (opportunity_key, limit),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT payload_json FROM opportunity_ledger "
                "ORDER BY observed_at DESC, id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    # -- watchlist --------------------------------------------------------
    def upsert_watch(
        self,
        artist_key: str,
        artist: str,
        max_price_usd: float | None,
        min_drop_pct: float,
        note: str,
        created_at: str,
    ) -> None:
        self.conn.execute(
            """INSERT INTO watchlist
               (artist_key, artist, max_price_usd, min_drop_pct, note, created_at)
               VALUES (?,?,?,?,?,?)
               ON CONFLICT(artist_key) DO UPDATE SET
                 artist=excluded.artist,
                 max_price_usd=excluded.max_price_usd,
                 min_drop_pct=excluded.min_drop_pct,
                 note=excluded.note""",
            (artist_key, artist, max_price_usd, float(min_drop_pct), note, created_at),
        )
        self.conn.commit()

    def list_watchlist(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT artist_key, artist, max_price_usd, min_drop_pct, note, created_at "
            "FROM watchlist ORDER BY artist COLLATE NOCASE"
        ).fetchall()
        return [dict(row) for row in rows]

    def remove_watch(self, artist_key: str) -> bool:
        cursor = self.conn.execute(
            "DELETE FROM watchlist WHERE artist_key=?", (artist_key,)
        )
        self.conn.commit()
        return cursor.rowcount > 0

    # -- portfolio holdings -----------------------------------------------
    def upsert_holding(self, holding: dict[str, Any]) -> None:
        self.conn.execute(
            """INSERT INTO portfolio_holdings
               (holding_key, artist, title, year, medium, acquisition_date,
                acquisition_cost_usd, insurance_value_usd, provenance_status,
                source_url, notes, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(holding_key) DO UPDATE SET
                 artist=excluded.artist,
                 title=excluded.title,
                 year=excluded.year,
                 medium=excluded.medium,
                 acquisition_date=excluded.acquisition_date,
                 acquisition_cost_usd=excluded.acquisition_cost_usd,
                 insurance_value_usd=excluded.insurance_value_usd,
                 provenance_status=excluded.provenance_status,
                 source_url=excluded.source_url,
                 notes=excluded.notes""",
            (
                holding["holding_key"], holding["artist"], holding["title"],
                holding.get("year", ""), holding.get("medium", ""),
                holding.get("acquisition_date", ""),
                holding.get("acquisition_cost_usd"),
                holding.get("insurance_value_usd"),
                holding.get("provenance_status", "unverified"),
                holding.get("source_url", ""),
                holding.get("notes", ""),
                holding["created_at"],
            ),
        )
        self.conn.commit()

    def list_holdings(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT holding_key, artist, title, year, medium, acquisition_date, "
            "acquisition_cost_usd, insurance_value_usd, provenance_status, "
            "source_url, notes, created_at "
            "FROM portfolio_holdings ORDER BY artist COLLATE NOCASE, title COLLATE NOCASE"
        ).fetchall()
        return [dict(row) for row in rows]

    def remove_holding(self, holding_key: str) -> bool:
        cursor = self.conn.execute(
            "DELETE FROM portfolio_holdings WHERE holding_key=?", (holding_key,)
        )
        self.conn.commit()
        return cursor.rowcount > 0
