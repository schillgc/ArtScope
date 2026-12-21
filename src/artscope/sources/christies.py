from __future__ import annotations

from urllib.parse import quote_plus

from artscope.config import Config
from artscope.models import Lot
from artscope.sources.base import SearchQuery, SourceResult, SourceStatus


class ChristiesSource:
    """Christie's has no public API. Sold-lot pages are publicly visible.

    This adapter is a best-effort, rate-limited HTML probe. It never bypasses
    access controls and records a gap on any non-200 response.
    """

    name = "christies"
    BASE = "https://www.christies.com/en/results"

    def __init__(self, config: Config):
        self.config = config

    def status(self) -> SourceStatus:
        if not self.config.enable_network:
            return SourceStatus.BLOCKED
        return SourceStatus.PUBLIC_ACCESS

    def search(self, query: SearchQuery) -> SourceResult:
        if not self.config.enable_network:
            return SourceResult(
                gaps=["christies: network disabled by configuration"],
                access_status=SourceStatus.BLOCKED.value,
            )
        try:
            import httpx  # type: ignore
        except ImportError:
            return SourceResult(
                gaps=["christies: httpx not installed (pip install 'artscope[net]')"],
                access_status=SourceStatus.BLOCKED.value,
            )

        url = f"{self.BASE}?keyword={quote_plus(query.artist or '')}"
        try:
            with httpx.Client(timeout=self.config.request_timeout,
                              follow_redirects=True) as client:
                resp = client.get(url, headers={"User-Agent": self.config.user_agent})
        except Exception as exc:  # noqa: BLE001
            return SourceResult(
                gaps=[f"christies: request failed ({type(exc).__name__})"],
                access_status=SourceStatus.BLOCKED.value,
            )

        if resp.status_code != 200:
            return SourceResult(
                gaps=[f"christies: HTTP {resp.status_code}"],
                access_status=SourceStatus.BLOCKED.value,
            )

        # Parsing is intentionally conservative: if bs4 is absent we record a
        # gap instead of guessing at HTML structure.
        try:
            from bs4 import BeautifulSoup  # type: ignore
        except ImportError:
            return SourceResult(
                gaps=["christies: beautifulsoup4 not installed; page not parsed"],
                access_status=SourceStatus.PUBLIC_ACCESS.value,
            )

        soup = BeautifulSoup(resp.text, "html.parser")
        lots: list[Lot] = []
        for idx, node in enumerate(soup.select("[data-testid='lot-card'], .lot-card")):
            if idx >= query.limit:
                break
            title = (node.get_text(" ", strip=True) or "").strip()
            if not title:
                continue
            lots.append(
                Lot(
                    id=f"christies-{idx}",
                    house="Christie's",
                    artist=query.artist or "",
                    title=title[:200],
                    source_url=url,
                    retrieved_at=__import__("time").strftime(
                        "%Y-%m-%dT%H:%M:%SZ", __import__("time").gmtime()
                    ),
                    access_status=SourceStatus.PUBLIC_ACCESS.value,
                )
            )
        gaps = [] if lots else ["christies: query returned no parseable records"]
        if query.window_months > 0:
            gaps.append(
                f"christies: window_months={query.window_months} not applied; "
                "the HTML probe does not expose sale dates"
            )
        return SourceResult(lots=lots, gaps=gaps,
                            access_status=SourceStatus.PUBLIC_ACCESS.value)
