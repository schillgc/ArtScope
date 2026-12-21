from __future__ import annotations

import math
from dataclasses import dataclass

from artscope.models import Lot
from artscope.normalize import cpi_adjust, year_of
from artscope.valuation.linalg import solve_linear

MEDIUM_FACTOR = {
    "oil": 1.0,
    "acrylic": 0.9,
    "masonite": 1.0,
    "paper": 0.35,
    "print": 0.2,
    "sculpture": 1.1,
    "other": 0.6,
}


@dataclass
class HedonicModel:
    weights: list[float]
    feature_names: list[str]
    n: int
    rmse: float

    def predict(self, features: list[float]) -> float:
        return sum(w * f for w, f in zip(self.weights, features))


def _medium_factor(medium: str | None) -> float:
    m = (medium or "").lower()
    for key, val in MEDIUM_FACTOR.items():
        if key in m:
            return val
    return MEDIUM_FACTOR["other"]


def _artist_tier(tier: int) -> float:
    return {3: 1.0, 2: 0.55, 1: 0.3}.get(int(tier), 0.2)


def features_for(
    lot: Lot,
    artist_tier: int = 2,
    exhibition_count: int = 0,
) -> list[float]:
    size = max(lot.size_cm or 60.0, 1.0)
    return [
        1.0,
        math.log(size),
        1.0 if lot.unique else 0.0,
        math.log1p(max(exhibition_count, 0)),
        _artist_tier(artist_tier),
        _medium_factor(lot.medium),
    ]


FEATURE_NAMES = [
    "intercept", "log_size", "unique", "log_exhibitions",
    "artist_tier", "medium_factor",
]


def fit_hedonic(
    lots: list[Lot],
    tiers: dict[str, int] | None = None,
    exhibitions: dict[str, int] | None = None,
    ridge: float = 0.5,
) -> HedonicModel | None:
    tiers = tiers or {}
    exhibitions = exhibitions or {}
    rows: list[list[float]] = []
    ys: list[float] = []
    for lot in lots:
        if lot.hammer is None or lot.hammer <= 0:
            continue
        sale_year = year_of(lot.sale_date) or 2024
        real = cpi_adjust(float(lot.hammer), sale_year, 2026)
        x = features_for(
            lot,
            artist_tier=tiers.get(lot.artist or "", 2),
            exhibition_count=exhibitions.get(lot.artist or "", 0),
        )
        rows.append(x)
        ys.append(math.log(real))
    if len(rows) < 3:
        return None

    k = len(rows[0])
    xtx = [[0.0] * k for _ in range(k)]
    xty = [0.0] * k
    for x, y in zip(rows, ys):
        for i in range(k):
            xty[i] += x[i] * y
            for j in range(k):
                xtx[i][j] += x[i] * x[j]
    for i in range(k):
        xtx[i][i] += ridge
    weights = solve_linear(xtx, xty)
    if weights is None:
        return None

    # RMSE in log space
    errs = [
        (sum(w * f for w, f in zip(weights, x)) - y) ** 2
        for x, y in zip(rows, ys)
    ]
    rmse = math.sqrt(sum(errs) / len(errs))
    return HedonicModel(weights=weights, feature_names=FEATURE_NAMES,
                        n=len(rows), rmse=rmse)


def predict_hedonic(
    model: HedonicModel,
    lot: Lot,
    artist_tier: int = 2,
    exhibition_count: int = 0,
) -> float:
    x = features_for(lot, artist_tier=artist_tier, exhibition_count=exhibition_count)
    log_price = model.predict(x)
    return math.exp(log_price)
