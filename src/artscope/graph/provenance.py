from __future__ import annotations

import re
from typing import Any

from artscope.graph.store import SQLiteGraphStore
from artscope.models import ProvenanceRisk

NAZI_ERA = (1933, 1945)
COLONIAL_ERA = (1880, 1970)
DEALER_FRAUD_WINDOWS = [(1990, 2000)]
MAX_CUSTODY_GAP_YEARS = 20

_YEAR_RE = re.compile(r"\b(1[4-9]\d{2}|20[0-2]\d)\b")
_RISK_KEYWORDS = (
    ("nazi_restitution_cue", re.compile(r"\b(nazi|gestapo|err|einsatzstab|jeu de paume|linz|confiscat\w*|looted|spoliat\w*|restitut\w*|forced sale|aryaniz\w*)\b", re.IGNORECASE)),
    ("dealer_fraud_cue", re.compile(r"\b(knoedler|glafira rosales|beltracchi|forger\w*|counterfeit)\b", re.IGNORECASE)),
    ("unresolved_custody_cue", re.compile(r"\b(whereabouts unknown|unknown collection|untraceable|gap in provenance|possibly|reportedly|anonymous)\b", re.IGNORECASE)),
)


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


def screen_provenance_text(text: str | None) -> dict[str, Any]:
    """Screen free-text museum/catalogue provenance narratives for risk cues.

    This is an automated triage aid — never a clean-title or legal finding.
    An empty narrative is returned as a coverage gap rather than clean title.
    """
    raw = (text or "").strip()
    if not raw:
        return {
            "years_mentioned": [],
            "flags": [],
            "keyword_cues": [],
            "coverage_gaps": ["provenance text is empty; silence is a gap, not clean title"],
            "review_required": True,
            "note": "Automated screening cue only; human archival verification is required.",
        }

    years = sorted({int(match) for match in _YEAR_RE.findall(raw)})
    flags: list[str] = []
    keyword_cues: list[str] = []

    if any(NAZI_ERA[0] <= y <= NAZI_ERA[1] for y in years):
        hit = [y for y in years if NAZI_ERA[0] <= y <= NAZI_ERA[1]]
        flags.append(
            f"nazi_era_1933_1945: provenance narrative mentions year(s) {', '.join(map(str, hit))}; "
            "verify HEAR Act and restitution registries"
        )
    for lo, hi in DEALER_FRAUD_WINDOWS:
        hit = [y for y in years if lo <= y <= hi]
        if hit and re.search(r"\b(dealer|gallery|new york|private collection)\b", raw, re.IGNORECASE):
            flags.append(
                f"dealer_fraud_window_{lo}_{hi}: narrative references gallery/dealer transfer in {', '.join(map(str, hit))}"
            )
    for a, b in zip(years, years[1:]):
        if b - a > MAX_CUSTODY_GAP_YEARS:
            flags.append(f"custody_gap: {b - a} years between mentioned dates {a} and {b}")

    for label, pattern in _RISK_KEYWORDS:
        matches = sorted({m.group(0).lower() for m in pattern.finditer(raw)})
        if matches:
            keyword_cues.append(f"{label}: {', '.join(matches)}")
            if label in {"nazi_restitution_cue", "dealer_fraud_cue"}:
                flags.append(f"{label}: narrative contains {', '.join(matches)}")

    return {
        "years_mentioned": years,
        "flags": sorted(set(flags)),
        "keyword_cues": sorted(set(keyword_cues)),
        "coverage_gaps": [
            "unstructured free-text provenance requires primary archival verification before any clean-title claim"
        ],
        "review_required": True,
        "note": "Automated screening cue only; human archival verification is required.",
    }
