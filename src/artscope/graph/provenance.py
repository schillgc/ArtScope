from __future__ import annotations

from typing import Any

from artscope.graph.store import SQLiteGraphStore
from artscope.models import ProvenanceRisk

NAZI_ERA = (1933, 1945)
COLONIAL_ERA = (1880, 1970)
DEALER_FRAUD_WINDOWS = [(1990, 2000)]
MAX_CUSTODY_GAP_YEARS = 20


def _year(value: Any) -> int | None:
    try:
        return int(str(value)[:4])
    except (ValueError, TypeError):
        return None


def get_provenance_chain(store: SQLiteGraphStore, artwork_id: str) -> list[dict[str, Any]]:
    """Return the ordered custody chain for an artwork node."""
    chain: list[dict[str, Any]] = []
    for edge in store.neighbors(artwork_id, direction="out"):
        if edge["type"] not in {"ACQUIRED_BY", "SOLD_AT", "EXHIBITED_AT"}:
            continue
        node = store.get_node(edge["neighbor"])
        chain.append({
            "event": edge["type"],
            "party": node.label if node else edge["neighbor"],
            "year": edge["props"].get("year") or (node.props.get("year") if node else None),
            "documented": bool(edge["props"].get("documented", True)),
            "source_url": edge["props"].get("source_url", ""),
            "synthetic": bool(edge["props"].get("synthetic", False)),
        })
    chain.sort(key=lambda e: _year(e.get("year")) or 0)
    return chain


def detect_risk_windows(chain: list[dict[str, Any]]) -> list[str]:
    flags: list[str] = []
    for event in chain:
        y = _year(event.get("year"))
        if y is None:
            continue
        if NAZI_ERA[0] <= y <= NAZI_ERA[1] and not event.get("documented", True):
            flags.append(f"nazi_era_1933_1945: undocumented transfer in {y}")
        if COLONIAL_ERA[0] <= y <= COLONIAL_ERA[1] and not event.get("documented", True):
            flags.append(f"colonial_era: undocumented transfer in {y}")
        for lo, hi in DEALER_FRAUD_WINDOWS:
            if lo <= y <= hi and not event.get("documented", True):
                flags.append(f"dealer_fraud_window_{lo}_{hi}: undocumented transfer in {y}")
    # Custody gaps
    years = sorted(y for y in (_year(e.get("year")) for e in chain) if y)
    for a, b in zip(years, years[1:]):
        if b - a > MAX_CUSTODY_GAP_YEARS:
            flags.append(f"custody_gap: {b - a} years between {a} and {b}")
    return sorted(set(flags))


def audit(
    store: SQLiteGraphStore,
    artwork_id: str,
    checked_databases: list[str] | None = None,
) -> ProvenanceRisk:
    chain = get_provenance_chain(store, artwork_id)
    flags = detect_risk_windows(chain)
    gaps: list[str] = []
    if not chain:
        gaps.append(f"no provenance events recorded for {artwork_id}")
    for event in chain:
        if not event.get("documented", True):
            gaps.append(
                f"{event['event']} in {event.get('year')}: record is silent"
            )
        y = _year(event.get("year"))
        if y and NAZI_ERA[0] <= y <= NAZI_ERA[1] and event.get("documented", True):
            gaps.append(
                f"nazi_era_1933_1945: documented transfer in {y}; "
                "verify HEAR Act and restitution status"
            )
        if event.get("synthetic"):
            gaps.append(
                f"{event['event']} in {event.get('year')}: synthetic seed event; "
                "verify against primary archives"
            )
    return ProvenanceRisk(
        flags=flags,
        coverage_gaps=sorted(set(gaps)),
        checked_databases=checked_databases or ["local_graph"],
        chain=chain,
    )
