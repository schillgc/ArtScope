"""Reference MCP stdio server template for ArtScope ``ARTSCOPE_MCP_SERVERS``.

Shows how to connect a compliant, licensed, or user-exported auction feed
(e.g. Phillips, Bonhams, or private gallery CSV) to ArtScope via newline-delimited
JSON-RPC without scraping restricted websites.

Configure in environment:
    export ARTSCOPE_MCP_SERVERS='[{"name":"custom_lots","command":["python","examples/mcp_phillips_server.py","my_lots.json"]}]'

Input JSON file format: list of lot objects containing ``id``, ``house``,
``artist``, ``title``, ``hammer`` (optional), ``estimate_low`` (optional),
``estimate_high`` (optional), ``currency``, ``sale_date``, ``source_url``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def _load_lots(path: Path | None) -> list[dict[str, Any]]:
    if path is None or not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def _handle(msg: dict[str, Any], lots: list[dict[str, Any]]) -> dict[str, Any]:
    msg_id = msg.get("id")
    method = msg.get("method")
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "artscope-mcp-template", "version": "0.1.0"},
            },
        }
    if method == "tools/call":
        params = msg.get("params") or {}
        if params.get("name") == "search_lots":
            args = params.get("arguments") or {}
            needle = str(args.get("artist") or "").casefold().strip()
            limit = max(1, min(int(args.get("limit") or 20), 200))
            matched = [
                lot for lot in lots
                if not needle or needle in str(lot.get("artist") or "").casefold()
            ][:limit]
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(matched)}],
                },
            }
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Unsupported method: {method}"},
    }


def main() -> int:
    lots_path = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    lots = _load_lots(lots_path)
    for line in sys.stdin:
        text = line.strip()
        if not text:
            continue
        try:
            msg = json.loads(text)
        except json.JSONDecodeError:
            continue
        resp = _handle(msg, lots)
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
