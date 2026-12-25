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
    r_squared: float = 0.0
    residual_bias: float = 0.0
    loo_rmse: float | None = None
    loo_bias: float | None = None
    loo_abs_errors: list[float] | None = None
    loo_weights: list[list[float]] | None = None

    def predict(self, features: list[float]) -> float:
        return sum(w * f for w, f in zip(self.weights, features))

    def prediction_interval(
        self, features: list[float], coverage: float = 0.90
    ) -> tuple[float, float]:
        """Return a jackknife+ band in the model's USD basis.

        Each held-out model predicts the target, and its held-out absolute
        residual expands that prediction. When fewer than three LOO fits are
        available, an in-sample RMSE fallback is used.
        This is a model prediction band, not an appraisal confidence interval.
        """
        coverage = min(max(float(coverage), 0.50), 0.99)
        errors = self.loo_abs_errors or []
        loo_models = self.loo_weights or []
        if len(errors) >= 3 and len(loo_models) == len(errors):
            alpha = 1.0 - coverage
            lower_candidates = sorted(
                sum(w * f for w, f in zip(weights, features)) - error
                for weights, error in zip(loo_models, errors)
            )
            upper_candidates = sorted(
                sum(w * f for w, f in zip(weights, features)) + error
                for weights, error in zip(loo_models, errors)
            )
            # Jackknife+ finite-sample order statistics, clamped for small n.
            lower_rank = max(0, min(len(errors) - 1, math.floor(alpha * (len(errors) + 1)) - 1))
            upper_rank = max(0, min(len(errors) - 1, math.ceil((1 - alpha) * (len(errors) + 1)) - 1))
            return math.exp(lower_candidates[lower_rank]), math.exp(upper_candidates[upper_rank])
        else:
            z = 1.645 if coverage >= 0.90 else 1.282
            spread = max(self.rmse, 0.0) * z
        center = self.predict(features)
        return math.exp(center - spread), math.exp(center + spread)

    @property
    def band_calibration(self) -> str:
        ready = len(self.loo_abs_errors or []) >= 3 and len(self.loo_weights or []) >= 3
        return "jackknife_plus" if ready else "rmse_fallback"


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


def _fit_weights(rows: list[list[float]], ys: list[float], ridge: float) -> list[float] | None:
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
    return solve_linear(xtx, xty)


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

    weights = _fit_weights(rows, ys, ridge)
    if weights is None:
        return None

    # In-sample diagnostics are intentionally exposed so downstream confidence
    # logic can identify poor fit rather than presenting a bare point estimate.
    residuals = [sum(w * f for w, f in zip(weights, x)) - y for x, y in zip(rows, ys)]
    rmse = math.sqrt(sum(error ** 2 for error in residuals) / len(residuals))
    mean_y = sum(ys) / len(ys)
    total = sum((value - mean_y) ** 2 for value in ys)
    residual_sum = sum(error ** 2 for error in residuals)
    r_squared = 1.0 - residual_sum / total if total > 0 else 0.0
    loo_errors: list[float] = []
    loo_weights: list[list[float]] = []
    if len(rows) >= 4:
        for held_out in range(len(rows)):
            train_rows = rows[:held_out] + rows[held_out + 1:]
            train_ys = ys[:held_out] + ys[held_out + 1:]
            fold_weights = _fit_weights(train_rows, train_ys, ridge)
            if fold_weights is None:
                loo_errors = []
                loo_weights = []
                break
            error = sum(w * f for w, f in zip(fold_weights, rows[held_out])) - ys[held_out]
            loo_errors.append(error)
            loo_weights.append(fold_weights)
    loo_rmse = (
        math.sqrt(sum(error ** 2 for error in loo_errors) / len(loo_errors))
        if loo_errors else None
    )
    return HedonicModel(weights=weights, feature_names=FEATURE_NAMES,
                        n=len(rows), rmse=rmse, r_squared=r_squared,
                        residual_bias=sum(residuals) / len(residuals),
                        loo_rmse=loo_rmse,
                        loo_bias=sum(loo_errors) / len(loo_errors) if loo_errors else None,
                        loo_abs_errors=[abs(error) for error in loo_errors],
                        loo_weights=loo_weights)


def predict_hedonic(
    model: HedonicModel,
    lot: Lot,
    artist_tier: int = 2,
    exhibition_count: int = 0,
) -> float:
    x = features_for(lot, artist_tier=artist_tier, exhibition_count=exhibition_count)
    log_price = model.predict(x)
    return math.exp(log_price)


def predict_hedonic_interval(
    model: HedonicModel,
    lot: Lot,
    artist_tier: int = 2,
    exhibition_count: int = 0,
    coverage: float = 0.90,
) -> tuple[float, float]:
    """Return a residual-based prediction band in real 2026 USD."""
    return model.prediction_interval(
        features_for(lot, artist_tier=artist_tier, exhibition_count=exhibition_count),
        coverage=coverage,
    )
