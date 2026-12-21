from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from artscope.models import Lot
from artscope.valuation.comparables import sale_date_of, within_window
from artscope.normalize import normalize_artist
from artscope.paths import data_dir
from artscope.sources.base import SearchQuery, SourceResult, SourceStatus


class LocalSeedSource:
    """Always-available synthetic seed dataset. Clearly flagged."""

    name = "local_seed"

    def __init__(self, path: Path | None = None):
        self.path = path or (data_dir() / "sample_lots.json")

    def status(self) -> SourceStatus:
        return SourceStatus.LOCAL_SEED

    def _load(self) -> list[dict]:
        if not self.path.is_file():
            return []
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []

    def search(self, query: SearchQuery) -> SourceResult:
        rows = self._load()
        if not rows:
            return SourceResult(
                gaps=[f"{self.name}: seed dataset missing or unreadable"],
                access_status=SourceStatus.BLOCKED.value,
            )
        if query.artist:
            target = normalize_artist(query.artist)
            rows = [r for r in rows if normalize_artist(r.get("artist", "")) == target]
        candidate_lots = [Lot.from_dict(r) for r in rows]
        if query.window_months > 0:
            dates = [d for d in (sale_date_of(l) for l in candidate_lots) if d]
            reference = max(dates, default=date.today())
            candidate_lots = [
                l for l in candidate_lots
                if within_window(l, reference, query.window_months)
            ]
        lots = candidate_lots[: query.limit]
        gaps = []
        if not lots:
            gaps.append(f"{self.name}: no seed lots matched artist={query.artist!r}")
        return SourceResult(lots=lots, gaps=gaps,
                            access_status=SourceStatus.LOCAL_SEED.value)
