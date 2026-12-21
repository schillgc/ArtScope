from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Protocol

from artscope.models import Lot


class SourceStatus(str, Enum):
    PUBLIC_ACCESS = "public_access"
    AUTH_REQUIRED = "auth_required"
    LICENSED_ACCESS = "licensed_access"
    BLOCKED = "blocked"
    PRICE_HIDDEN = "price_hidden"
    LOCAL_SEED = "local_seed"


@dataclass
class SearchQuery:
    artist: str | None = None
    medium: str | None = None
    window_months: int = 24
    limit: int = 50


@dataclass
class SourceResult:
    lots: list[Lot] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    access_status: str = SourceStatus.PUBLIC_ACCESS.value


class SourceAdapter(Protocol):
    name: str

    def status(self) -> SourceStatus: ...
    def search(self, query: SearchQuery) -> SourceResult: ...
