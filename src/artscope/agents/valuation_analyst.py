from __future__ import annotations

from artscope.agents.base import Agent, AgentContext
from artscope.models import Evidence, Lot, Valuation
from artscope.normalize import cpi_adjust, median, normalize_artist, year_of
from artscope.valuation.comparables import select_comparables
from artscope.valuation.hedonic import (
    fit_hedonic,
    predict_hedonic,
    predict_hedonic_interval,
)

CONFIDENCE_ORDER = {"low": 0, "medium": 1, "high": 2}
INVESTMENT_ORDER = {"educational_only": 0, "watch": 1, "opportunity": 2, "avoid": 3}


def _cap_confidence(confidence: str, ceiling: str) -> str:
    return confidence if CONFIDENCE_ORDER[confidence] <= CONFIDENCE_ORDER[ceiling] else ceiling


def _investment_tier(n: int) -> str:
    """Map comparable count (n) to investment signal type.
    
    - 8+ comparables with good model: opportunity
    - 3-7 comparables with good model: watch
    - Fewer comparables: educational_only
    """
    if n >= 8:
        return "opportunity"
    elif n >= 3:
        return "watch"
    else:
        return "educational_only"


class ValuationAnalyst(Agent):
    name = "valuation_analyst"

    def run(self, ctx: AgentContext) -> dict:
        lots: list[Lot] = ctx.state.get("lots", [])
        artist = ctx.query.get("artist", "")
        node = ctx.graph.get_node(f"artist:{normalize_artist(artist)}")
        tier = int((node.props.get("tier") if node else 2) or 2)
        exhibitions = int((node.props.get("exhibitions_count") if node else 0) or 0)

        target = next(
            (l for l in lots if l.medium and l.hammer is not None),
            lots[0] if lots else None,
        )
        if target is None:
            valuation = Valuation(
                confidence="low",
                method="no_data",
                notes=["no lots available for valuation"],
            )
            ctx.state["valuation"] = valuation.to_dict()
            ctx.state.setdefault("coverage_gaps", []).append(
                "valuation: no lots available"
            )
            ctx.record(self.name, confidence="low", method="no_data")
            return ctx.state

        # Never mutate source lots. Real-2026 figures are derived locally so the
        # evidence bundle keeps the original nominal prices.
        def real_price(lot: Lot) -> float | None:
            if lot.hammer is None:
                return None
            sale_year = year_of(lot.sale_date) or year_of(lot.retrieved_at) or 2024
            return cpi_adjust(float(lot.hammer), sale_year, 2026)

        priced = [l for l in lots if l.hammer is not None]
        comparables = select_comparables(
            target,
            lots,
            window_months=int(ctx.query.get("window_months", 24)),
        )
        model = fit_hedonic(
            lots,
            tiers={artist: tier},
            exhibitions={artist: exhibitions},
        )

        notes: list[str] = []
        gaps: list[str] = []
        if target.synthetic:
            notes.append("seed lots are synthetic; valuation is illustrative only")

        assumed_dates = [l.id for l in priced if year_of(l.sale_date) is None]
        assumed_sizes = [l.id for l in priced if l.size_cm is None]
        if assumed_dates:
            gaps.append(
                "valuation: sale year missing for "
                f"{len(assumed_dates)} lot(s); nearest CPI year used"
            )
        if assumed_sizes:
            gaps.append(
                f"valuation: size missing for {len(assumed_sizes)} lot(s); 60 cm assumed"
            )

        point: float | None = None
        model_band: tuple[float, float] | None = None
        if model is not None:
            point = predict_hedonic(
                model, target, artist_tier=tier, exhibition_count=exhibitions
            )
            model_band = predict_hedonic_interval(
                model, target, artist_tier=tier, exhibition_count=exhibitions
            )
            notes.append(
                f"hedonic fit: n={model.n}, in-sample log-RMSE={model.rmse:.3f}, "
                f"LOO log-RMSE={model.loo_rmse if model.loo_rmse is not None else 'unavailable'}, "
                f"LOO bias={model.loo_bias if model.loo_bias is not None else 'unavailable'}, "
                f"R²={model.r_squared:.3f}; band={model.band_calibration}"
            )
            if (
                model.r_squared < 0.25
                or (model.loo_bias is not None and abs(model.loo_bias) > 0.15)
                or model.band_calibration != "jackknife_plus"
            ):
                gaps.append(
                    "valuation: hedonic fit is weak, biased, or lacks enough "
                    "leave-one-out residuals for calibrated bands; treat its "
                    "model band as exploratory"
                )

        comp_prices = [p for p in (real_price(c) for c in comparables) if p]
        comp_median = median(comp_prices)
        if comp_median and point:
            notes.append(
                f"hedonic point ${point:,.0f} vs comparable median ${comp_median:,.0f}"
            )
        if not comparables:
            gaps.append("valuation: no usable comparables; range is model-derived only")

        # Every price fact emitted as evidence carries source_url/retrieved_at.
        price_evidence: list[Evidence] = []
        for lot in [target, *comparables][:11]:
            price = real_price(lot)
            if price is None:
                continue
            if not lot.source_url or not lot.retrieved_at:
                gaps.append(
                    f"valuation: lot {lot.id} lacks source_url/retrieved_at; "
                    "excluded from price evidence"
                )
                continue
            price_evidence.append(Evidence(
                claim=(
                    f"lot {lot.id}: nominal {lot.currency} {lot.hammer:,.0f}; "
                    f"real 2026 USD {price:,.0f}"
                ),
                source_url=lot.source_url,
                retrieved_at=lot.retrieved_at,
                access_status=lot.access_status,
            ))

        n = len(comp_prices)
        # Base confidence on comparable count and model quality
        if n < 3 or model is None:
            # Too few comparables; valuation is model-derived only or impossible
            if n == 0 and model is None:
                confidence = "low"
            elif n < 3 and model is not None:
                # Some model fit but very few comparables support it
                confidence = "low"
            else:
                confidence = "medium"
        elif n < 8:
            # Moderate comparables: confidence scales with model quality
            if model and model.r_squared and model.r_squared >= 0.5 and model.loo_rmse and model.loo_rmse < 0.3:
                confidence = "high"
            else:
                confidence = "medium"
        else:
            # 8+ comparables: good base, refine by model fit
            if model and model.r_squared and model.r_squared >= 0.4 and model.loo_rmse and model.loo_rmse < 0.35:
                # Strong fit with many comparables
                if point and comp_median:
                    ratio = abs(point - comp_median) / max(comp_median, 1)
                    if ratio < 0.4:
                        confidence = "high"
                    elif ratio < 0.6:
                        confidence = "medium"
                    else:
                        confidence = "low"
                else:
                    confidence = "medium"
            else:
                confidence = "low" if (model and model.r_squared < 0.2) else "medium"

        synthetic_comps = [c for c in comparables if c.synthetic]
        if synthetic_comps:
            # Synthetic lots reduce confidence by one level
            confidence = _cap_confidence(
                confidence, "low" if len(synthetic_comps) == n else "medium"
            )
        if assumed_dates or assumed_sizes:
            # Missing data reduces confidence to medium at most
            confidence = _cap_confidence(confidence, "medium")

        if point:
            if comp_prices:
                low = min(model_band[0], min(comp_prices) * 0.9) if model_band else min(point * 0.8, min(comp_prices) * 0.9)
                high = max(model_band[1], max(comp_prices) * 1.1) if model_band else max(point * 1.25, max(comp_prices) * 1.1)
            else:
                low, high = model_band or (point * 0.8, point * 1.25)
                notes.append(
                    "range uses the 90% leave-one-out jackknife+ hedonic band; "
                    "no comparable sales available"
                )
            valuation = Valuation(
                low_usd=round(low, 2),
                high_usd=round(high, 2),
                point_usd=round(point, 2),
                real_2026_usd=True,
                confidence=confidence,
                method="hedonic+comparables" if comp_prices else "hedonic_only",
                comparables_used=n,
                notes=notes,
            )
        else:
            valuation = Valuation(
                low_usd=None, high_usd=None, point_usd=None,
                real_2026_usd=True, confidence="low",
                method="insufficient_data",
                comparables_used=n,
                notes=notes + ["no hedonic fit possible"],
            )

        ctx.state["valuation"] = valuation.to_dict()
        ctx.state.setdefault("evidence", []).extend(price_evidence)
        ctx.state.setdefault("coverage_gaps", []).extend(gaps)
        ctx.record(self.name, confidence=valuation.confidence,
                   comparables=n, method=valuation.method,
                   investment_tier=_investment_tier(valuation.confidence, n))
        return ctx.state
