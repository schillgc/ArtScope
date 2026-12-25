from __future__ import annotations

import json
import queue
import subprocess
import threading
import time
from typing import Any

from artscope.config import Config
from artscope.models import Lot
from artscope.sources.base import SearchQuery, SourceResult, SourceStatus


class GenericMCPAdapter:
    """Minimal MCP stdio client.

    Speaks newline-delimited JSON-RPC to a child process. Used for auction-house
    MCP servers (Phillips, Bonhams, aggregators). Fails closed: any error is
    recorded as a coverage gap.
    """

    def __init__(self, name: str, command: list[str], config: Config):
        self.name = name
        self.command = command
        self.config = config

    def status(self) -> SourceStatus:
        if not self.config.enable_network:
            return SourceStatus.BLOCKED
        return SourceStatus.PUBLIC_ACCESS

    def _read_line(self, proc: subprocess.Popen[str]) -> str | None:
        assert proc.stdout
        result: queue.Queue[str | None] = queue.Queue(maxsize=1)

        def reader() -> None:
            try:
                result.put(proc.stdout.readline())
            except Exception:  # noqa: BLE001 - recorded as a gap by caller
                result.put(None)

        threading.Thread(target=reader, daemon=True).start()
        try:
            return result.get(timeout=self.config.request_timeout)
        except queue.Empty:
            return None

    def _rpc(self, payload: dict[str, Any], proc: subprocess.Popen[str]) -> dict[str, Any] | None:
        assert proc.stdin and proc.stdout
        proc.stdin.write(json.dumps(payload) + "\n")
        proc.stdin.flush()
        line = self._read_line(proc)
        if not line:
            return None
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            return None

    def search(self, query: SearchQuery) -> SourceResult:
        if not self.config.enable_network:
            return SourceResult(gaps=[f"{self.name}: network disabled"],
                                access_status=SourceStatus.BLOCKED.value)
        try:
            proc = subprocess.Popen(
                self.command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
            )
        except Exception as exc:  # noqa: BLE001
            return SourceResult(
                gaps=[f"{self.name}: could not start MCP server ({type(exc).__name__})"],
                access_status=SourceStatus.BLOCKED.value,
            )

        try:
            init = self._rpc(
                {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                 "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                            "clientInfo": {"name": "artscope", "version": "0.1.0"}}},
                proc,
            )
            if not init or "error" in init:
                return SourceResult(
                    gaps=[f"{self.name}: MCP initialize failed"],
                    access_status=SourceStatus.BLOCKED.value,
                )
            resp = self._rpc(
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                 "params": {"name": "search_lots", "arguments": {
                     "artist": query.artist or "", "limit": query.limit}}},
                proc,
            )
            if not resp or "error" in resp:
                return SourceResult(
                    gaps=[f"{self.name}: MCP tools/call failed"],
                    access_status=SourceStatus.BLOCKED.value,
                )
        finally:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:  # noqa: BLE001
                proc.kill()
            finally:
                for stream in (proc.stdin, proc.stdout):
                    if stream is not None:
                        try:
                            stream.close()
                        except Exception:  # noqa: BLE001
                            pass

        content = (resp.get("result") or {}).get("content") or []
        raw: list[dict[str, Any]] = []
        for item in content:
            if item.get("type") == "text":
                try:
                    parsed = json.loads(item.get("text", "[]"))
                    if isinstance(parsed, list):
                        raw.extend(parsed)
                except json.JSONDecodeError:
                    continue

        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        lots = [
            Lot(
                id=f"{self.name}-{r.get('id') or i}",
                house=r.get("house") or self.name,
                artist=r.get("artist") or query.artist or "",
                title=r.get("title") or "(untitled)",
                year=r.get("year"),
                medium=r.get("medium"),
                estimate_low=r.get("estimate_low"),
                estimate_high=r.get("estimate_high"),
                hammer=r.get("hammer"),
                currency=r.get("currency", "USD"),
                sale_date=r.get("sale_date"),
                source_url=r.get("source_url", ""),
                retrieved_at=now,
                access_status=SourceStatus.PUBLIC_ACCESS.value,
            )
            for i, r in enumerate(raw[: query.limit])
        ]
        gaps = [] if lots else [f"{self.name}: MCP returned no records"]
        if query.window_months > 0:
            gaps.append(
                f"{self.name}: window_months={query.window_months} not applied; "
                "MCP records must expose sale_date to support filtering"
            )
        return SourceResult(lots=lots, gaps=gaps,
                            access_status=SourceStatus.PUBLIC_ACCESS.value)
