from __future__ import annotations

from artscope.agents.base import Agent, AgentContext
from artscope.models import Evidence, Lot, Valuation
from artscope.normalize import cpi_adjust, median, normalize_artist, year_of
from artscope.valuation.comparables import select_comparables
from artscope.valuation.hedonic import fit_hedonic, predict_hedonic

CONFIDENCE_ORDER = {"low": 0, "medium": 1, "high": 2}


def _cap_confidence(confidence: str, ceiling: str) -> str:
    return confidence if CONFIDENCE_ORDER[confidence] <= CONFIDENCE_ORDER[ceiling] else ceiling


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
        if model is not None:
            point = predict_hedonic(
                model, target, artist_tier=tier, exhibition_count=exhibitions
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
        if n < 3 or model is None:
            confidence = "low"
        elif n < 8:
            confidence = "medium"
        else:
            confidence = "medium"
            if model.rmse < 0.35 and comp_median and point:
                ratio = abs(point - comp_median) / max(comp_median, 1)
                if ratio < 0.5:
                    confidence = "high"

        synthetic_comps = [c for c in comparables if c.synthetic]
        if synthetic_comps:
            confidence = _cap_confidence(
                confidence, "low" if len(synthetic_comps) == n else "medium"
            )
        if assumed_dates or assumed_sizes:
            confidence = _cap_confidence(confidence, "medium")

        if point:
            if comp_prices:
                low = min(point * 0.8, min(comp_prices) * 0.9)
                high = max(point * 1.25, max(comp_prices) * 1.1)
            else:
                low = point * 0.8
                high = point * 1.25
                notes.append("range extrapolated from hedonic model; no comparables")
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
                   comparables=n, method=valuation.method)
        return ctx.state
