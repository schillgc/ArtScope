"""Transparent total-acquisition-cost and break-even resale calculator.

Auction hammer prices and Buy Now asks rarely reflect total economic cost.
All fee percentages and flat dollar expenses are explicit user-supplied inputs;
no house-specific fee schedule is guessed or hardcoded as current fact.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class CostBreakdown:
    """Deterministic all-in cost and break-even calculation in USD."""

    hammer_or_ask_usd: float
    buyers_premium_pct: float
    buyers_premium_usd: float
    tax_pct: float
    tax_usd: float
    shipping_and_insurance_usd: float
    framing_and_conservation_usd: float
    total_acquisition_cost_usd: float
    seller_commission_pct: float
    resale_misc_cost_usd: float
    holding_years: float
    annual_holding_cost_usd: float
    total_holding_cost_usd: float
    total_economic_cost_usd: float
    breakeven_resale_usd: float
    target_resale_usd: float | None
    net_resale_proceeds_usd: float | None
    net_profit_usd: float | None
    net_roi_pct: float | None
    annualized_roi_pct: float | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def calculate_costs(
    hammer_or_ask_usd: float,
    *,
    buyers_premium_pct: float = 0.0,
    tax_pct: float = 0.0,
    shipping_and_insurance_usd: float = 0.0,
    framing_and_conservation_usd: float = 0.0,
    seller_commission_pct: float = 0.0,
    resale_misc_cost_usd: float = 0.0,
    holding_years: float = 0.0,
    annual_holding_cost_usd: float = 0.0,
    target_resale_usd: float | None = None,
) -> CostBreakdown:
    """Compute all-in acquisition cost, break-even resale, and optional net ROI.

    Raises ``ValueError`` for negative prices/costs or seller commissions >= 100%.
    """
    price = float(hammer_or_ask_usd)
    bp_pct = float(buyers_premium_pct)
    tx_pct = float(tax_pct)
    ship = float(shipping_and_insurance_usd)
    cons = float(framing_and_conservation_usd)
    sell_pct = float(seller_commission_pct)
    resale_misc = float(resale_misc_cost_usd)
    years = float(holding_years)
    annual_hold = float(annual_holding_cost_usd)

    if price <= 0:
        raise ValueError("hammer_or_ask_usd must be positive")
    for name, value in (
        ("buyers_premium_pct", bp_pct),
        ("tax_pct", tx_pct),
        ("shipping_and_insurance_usd", ship),
        ("framing_and_conservation_usd", cons),
        ("seller_commission_pct", sell_pct),
        ("resale_misc_cost_usd", resale_misc),
        ("holding_years", years),
        ("annual_holding_cost_usd", annual_hold),
    ):
        if value < 0:
            raise ValueError(f"{name} cannot be negative")
    if sell_pct >= 100.0:
        raise ValueError("seller_commission_pct must be strictly below 100")

    bp_usd = price * (bp_pct / 100.0)
    tax_usd = (price + bp_usd) * (tx_pct / 100.0)
    acq_total = price + bp_usd + tax_usd + ship + cons
    hold_total = years * annual_hold
    economic_total = acq_total + hold_total

    net_keep_factor = 1.0 - (sell_pct / 100.0)
    breakeven = (economic_total + resale_misc) / net_keep_factor

    net_proceeds: float | None = None
    net_profit: float | None = None
    net_roi: float | None = None
    cagr: float | None = None
    if target_resale_usd is not None:
        target = float(target_resale_usd)
        if target <= 0:
            raise ValueError("target_resale_usd must be positive")
        net_proceeds = target * net_keep_factor - resale_misc
        net_profit = net_proceeds - economic_total
        net_roi = (net_profit / economic_total) * 100.0 if economic_total > 0 else None
        if years > 0 and net_proceeds > 0 and economic_total > 0:
            cagr = ((net_proceeds / economic_total) ** (1.0 / years) - 1.0) * 100.0

    def _r(value: float | None) -> float | None:
        return round(value, 2) if value is not None else None

    return CostBreakdown(
        hammer_or_ask_usd=round(price, 2),
        buyers_premium_pct=bp_pct,
        buyers_premium_usd=round(bp_usd, 2),
        tax_pct=tx_pct,
        tax_usd=round(tax_usd, 2),
        shipping_and_insurance_usd=round(ship, 2),
        framing_and_conservation_usd=round(cons, 2),
        total_acquisition_cost_usd=round(acq_total, 2),
        seller_commission_pct=sell_pct,
        resale_misc_cost_usd=round(resale_misc, 2),
        holding_years=years,
        annual_holding_cost_usd=round(annual_hold, 2),
        total_holding_cost_usd=round(hold_total, 2),
        total_economic_cost_usd=round(economic_total, 2),
        breakeven_resale_usd=round(breakeven, 2),
        target_resale_usd=_r(float(target_resale_usd)) if target_resale_usd is not None else None,
        net_resale_proceeds_usd=_r(net_proceeds),
        net_profit_usd=_r(net_profit),
        net_roi_pct=_r(net_roi),
        annualized_roi_pct=_r(cagr),
    )
