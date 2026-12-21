from __future__ import annotations

import json
import time

from artscope.config import Config
from artscope.models import Lot
from artscope.sources.base import SearchQuery, SourceResult, SourceStatus

GRAPHQL_URL = "https://www.sothebys.com/api/graphql"

# Best-effort keyless query. The public endpoint is undocumented and may change;
# failures are recorded as gaps rather than raised.
_QUERY = """
query SearchLots($q: String!) {
  search(query: $q, types: [LOT]) {
    results { id title url }
  }
}
"""


class SothebysSource:
    name = "sothebys"

    def __init__(self, config: Config):
        self.config = config

    def status(self) -> SourceStatus:
        if not self.config.enable_network:
            return SourceStatus.BLOCKED
        return SourceStatus.PUBLIC_ACCESS

    def search(self, query: SearchQuery) -> SourceResult:
        if not self.config.enable_network:
            return SourceResult(
                gaps=["sothebys: network disabled by configuration"],
                access_status=SourceStatus.BLOCKED.value,
            )
        try:
            import httpx  # type: ignore
        except ImportError:
            return SourceResult(
                gaps=["sothebys: httpx not installed (pip install 'artscope[net]')"],
                access_status=SourceStatus.BLOCKED.value,
            )

        payload = {"query": _QUERY, "variables": {"q": query.artist or ""}}
        headers = {
            "User-Agent": self.config.user_agent,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        try:
            with httpx.Client(timeout=self.config.request_timeout) as client:
                resp = client.post(GRAPHQL_URL, json=payload, headers=headers)
            if resp.status_code != 200:
                return SourceResult(
                    gaps=[f"sothebys: HTTP {resp.status_code}"],
                    access_status=SourceStatus.BLOCKED.value,
                )
            data = resp.json()
        except Exception as exc:  # noqa: BLE001 - graceful degradation contract
            return SourceResult(
                gaps=[f"sothebys: request failed ({type(exc).__name__})"],
                access_status=SourceStatus.BLOCKED.value,
            )

        results = (
            (data.get("data") or {}).get("search") or {}
        ).get("results") or []
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        lots = [
            Lot(
                id=f"sothebys-{r.get('id')}",
                house="Sotheby's",
                artist=query.artist or "",
                title=r.get("title") or "(untitled listing)",
                source_url=r.get("url") or "",
                retrieved_at=now,
                access_status=SourceStatus.PUBLIC_ACCESS.value,
                synthetic=False,
            )
            for r in results[: query.limit]
        ]
        gaps = [] if lots else ["sothebys: query returned no records"]
        if query.window_months > 0:
            gaps.append(
                f"sothebys: window_months={query.window_months} not applied; "
                "this endpoint does not expose sale dates"
            )
        return SourceResult(lots=lots, gaps=gaps,
                            access_status=SourceStatus.PUBLIC_ACCESS.value)
