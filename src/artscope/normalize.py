from __future__ import annotations

import csv
import unicodedata
from functools import lru_cache
from pathlib import Path

from artscope.paths import data_dir

_FALLBACK_CPI = {2026: 330.0}


@lru_cache(maxsize=1)
def _cpi_table() -> dict[int, float]:
    path: Path = data_dir() / "cpi_series.csv"
    table: dict[int, float] = {}
    if path.is_file():
        with path.open(newline="", encoding="utf-8") as fh:
            rows = (line for line in fh if not line.lstrip().startswith("#"))
            for row in csv.DictReader(rows):
                try:
                    table[int(row["year"])] = float(row["cpi_u"])
                except (KeyError, ValueError, TypeError):
                    continue
    return table or _FALLBACK_CPI


def cpi_adjust(amount: float, from_year: int, to_year: int = 2026) -> float:
    table = _cpi_table()
    if from_year not in table or to_year not in table:
        # Nearest available year, recorded elsewhere as a coverage gap.
        from_year = min(table, key=lambda y: abs(y - from_year))
        to_year = min(table, key=lambda y: abs(y - to_year))
    return amount * (table[to_year] / table[from_year])


def year_of(date_or_year: str | None) -> int | None:
    if not date_or_year:
        return None
    digits = "".join(ch for ch in str(date_or_year)[:4] if ch.isdigit())
    return int(digits) if len(digits) == 4 else None


def normalize_artist(name: str) -> str:
    s = unicodedata.normalize("NFKD", name)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return " ".join(s.casefold().split())


def median(values: list[float]) -> float | None:
    if not values:
        return None
    s = sorted(values)
    n = len(s)
    mid = n // 2
    return s[mid] if n % 2 else (s[mid - 1] + s[mid]) / 2.0


def quantile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    if len(s) == 1:
        return s[0]
    pos = (len(s) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    frac = pos - lo
    return s[lo] * (1 - frac) + s[hi] * frac
