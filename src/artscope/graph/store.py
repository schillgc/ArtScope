from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class Node:
    id: str
    type: str
    label: str
    props: dict[str, Any]


GRAPH_SCHEMA = """
CREATE TABLE IF NOT EXISTS graph_nodes (
    id TEXT PRIMARY KEY, type TEXT NOT NULL, label TEXT, props_json TEXT
);

CREATE TABLE IF NOT EXISTS graph_edges (
    src TEXT NOT NULL, dst TEXT NOT NULL, type TEXT NOT NULL, props_json TEXT,
    PRIMARY KEY (src, dst, type)
);

CREATE INDEX IF NOT EXISTS idx_graph_edges_src ON graph_edges(src);
CREATE INDEX IF NOT EXISTS idx_graph_edges_dst ON graph_edges(dst);
"""


class SQLiteGraphStore:
    """Local-first graph store. Edges are triples with JSON properties."""

    def __init__(self, db_path: Path):
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path), timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA busy_timeout=30000")
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(GRAPH_SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def upsert_node(self, node_id: str, type_: str, label: str,
                    props: dict[str, Any] | None = None) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO graph_nodes (id, type, label, props_json) VALUES (?,?,?,?)",
            (node_id, type_, label, json.dumps(props or {}, default=str)),
        )
        self.conn.commit()

    def get_node(self, node_id: str) -> Node | None:
        row = self.conn.execute(
            "SELECT * FROM graph_nodes WHERE id=?", (node_id,)
        ).fetchone()
        if not row:
            return None
        return Node(row["id"], row["type"], row["label"],
                    json.loads(row["props_json"] or "{}"))

    def add_edge(self, src: str, dst: str, type_: str,
                 props: dict[str, Any] | None = None) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO graph_edges (src, dst, type, props_json) VALUES (?,?,?,?)",
            (src, dst, type_, json.dumps(props or {}, default=str)),
        )
        self.conn.commit()

    def neighbors(self, node_id: str, edge_type: str | None = None,
                  direction: str = "out") -> list[dict[str, Any]]:
        col = "src" if direction == "out" else "dst"
        other = "dst" if direction == "out" else "src"
        sql = f"SELECT * FROM graph_edges WHERE {col}=?"
        params: list[Any] = [node_id]
        if edge_type:
            sql += " AND type=?"
            params.append(edge_type)
        rows = self.conn.execute(sql, params).fetchall()
        out = []
        for r in rows:
            out.append({
                "neighbor": r[other],
                "type": r["type"],
                "props": json.loads(r["props_json"] or "{}"),
            })
        return out

    def stats(self) -> dict[str, int]:
        n = self.conn.execute("SELECT COUNT(*) c FROM graph_nodes").fetchone()["c"]
        e = self.conn.execute("SELECT COUNT(*) c FROM graph_edges").fetchone()["c"]
        return {"nodes": n, "edges": e}

    def all_nodes(self, type_: str | None = None) -> list[Node]:
        sql = "SELECT * FROM graph_nodes"
        params: list[Any] = []
        if type_:
            sql += " WHERE type=?"
            params.append(type_)
        rows = self.conn.execute(sql, params).fetchall()
        return [
            Node(r["id"], r["type"], r["label"], json.loads(r["props_json"] or "{}"))
            for r in rows
        ]


def get_graph_store(db_path: Path) -> SQLiteGraphStore:
    return SQLiteGraphStore(db_path)
