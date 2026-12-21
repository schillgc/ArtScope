from __future__ import annotations

from datetime import date

from artscope.models import Lot
from artscope.normalize import normalize_artist, year_of


def select_comparables(
    target: Lot,
    pool: list[Lot],
    window_months: int = 36,
) -> list[Lot]:
    """Select comparable lots: same artist, compatible medium, recent."""
    target_artist = normalize_artist(target.artist or "")
    candidate_dates = [_sale_date(lot) for lot in pool if lot.hammer is not None]
    reference = max((d for d in candidate_dates if d), default=date.today())

    out: list[Lot] = []
    for lot in pool:
        if lot.id == target.id:
            continue
        if normalize_artist(lot.artist or "") != target_artist:
            continue
        if lot.hammer is None:
            continue
        if target.medium and lot.medium:
            t = target.medium.lower()
            c = lot.medium.lower()
            if not (t in c or c in t or _medium_family(t) == _medium_family(c)):
                continue
        if window_months > 0 and not _within_window(lot, reference, window_months):
            continue
        out.append(lot)
    out.sort(key=lambda l: l.sale_date or "", reverse=True)
    return out[:25]


def _sale_date(lot: Lot) -> date | None:
    raw = (lot.sale_date or "").strip()
    if raw:
        try:
            return date.fromisoformat(raw[:10])
        except ValueError:
            pass
    year = year_of(raw) or year_of(lot.retrieved_at)
    return date(year, 1, 1) if year else None


def _within_window(lot: Lot, reference: date, window_months: int) -> bool:
    sale = _sale_date(lot)
    if sale is None:
        # Unknown date: keep the lot but the valuation analyst records the
        # assumption as a coverage gap rather than silently dropping evidence.
        return True
    months = (reference.year - sale.year) * 12 + reference.month - sale.month
    return -1 <= months <= window_months


sale_date_of = _sale_date
within_window = _within_window


def _medium_family(medium: str) -> str:
    m = medium.lower()
    if "oil" in m or "masonite" in m:
        return "oil"
    if "acrylic" in m:
        return "acrylic"
    if "watercolor" in m or "ink" in m or "paper" in m or "drawing" in m:
        return "paper"
    if "print" in m or "lithograph" in m or "etching" in m:
        return "print"
    if "sculpture" in m or "bronze" in m:
        return "sculpture"
    return "other"
