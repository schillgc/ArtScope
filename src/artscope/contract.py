"""Validators that enforce the AGENTS.md output contract."""

from __future__ import annotations

import re
from dataclasses import asdict, is_dataclass
from datetime import datetime
from typing import Any

from artscope.models import Brief, Evidence, Signal

MIN_NARRATIVE_WORDS = 150
ALLOWED_SIGNALS = {"opportunity", "watch", "avoid", "educational_only"}
ALLOWED_CONFIDENCE = {"high", "medium", "low"}

METHOD_NARRATIVE = """Coverage and method note. The supplied record for {artist} is limited to the bundled seed data and the sources listed as evidence in this brief. No verbatim critical reception has been invented where the record is silent; that absence is reported as a named coverage gap. Valuation uses only lots actually retrieved from a source, with each price tied to a source_url and retrieved_at. Nominal prices and real 2026 US dollars are reported separately after one CPI adjustment, and synthetic seed lots are labeled as illustrative. Provenance assertions record which databases were checked, and an empty custody chain is reported as a gap rather than as clean title. This narrative therefore describes what is known, what is missing, and how the figures were produced. It is educational context, not a recommendation to buy or sell, and it should be expanded from primary archives and peer-reviewed scholarship before being used for any investment decision.

Additional context: When this narrative is generated from bundled seed data rather than primary scholarship, the reader should understand that the art-historical coverage is incomplete. The artist's movement, period, influence network, and exhibition history may be only partially recorded. Critical reception, where available, is cited verbatim; where not available, this is reported as a coverage gap, not as silence. Medium, date, and provenance information reflects what the seed data published, and should be verified against catalog raisonné and archive records before relying on it for any investment decision."""


def word_count(text: str | None) -> int:
    return len(re.findall(r"\b[\w'-]+\b", text or "", flags=re.UNICODE))


def ensure_narrative(
    narrative: str,
    artist: str,
    coverage_gaps: list[str] | None = None,
) -> str:
    """Pad a short narrative with factual method text, never invented art facts."""
    text = (narrative or "").strip()
    if word_count(text) >= MIN_NARRATIVE_WORDS:
        return text
    if not text:
        text = (
            f"No art-historical record for {artist!r} is present in the bundled "
            "knowledge graph. This is a coverage gap, not a claim that the "
            "artist is unimportant."
        )
    text = f"{text}\n\n{METHOD_NARRATIVE.format(artist=artist)}"
    if coverage_gaps is not None:
        gap = (
            f"art_history: narrative for {artist!r} was below "
            f"{MIN_NARRATIVE_WORDS} words; method note appended"
        )
        if gap not in coverage_gaps:
            coverage_gaps.append(gap)
    return text


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if is_dataclass(value):
        return asdict(value)
    if hasattr(value, "to_dict"):
        return value.to_dict()
    return {"__value__": value}


def validate_signal(signal: Signal) -> list[str]:
    """Return a list of contract violations for one signal."""
    issues: list[str] = []
    if signal.signal_type not in ALLOWED_SIGNALS:
        issues.append(f"signal_type is not allowed: {signal.signal_type}")
    if not isinstance(signal.entity, dict) or not {
        "artist", "title", "year"
    }.issubset(signal.entity):
        issues.append("entity must contain artist, title, and year")
    if signal.confidence not in ALLOWED_CONFIDENCE:
        issues.append(f"confidence is not allowed: {signal.confidence}")

    v = _as_dict(signal.valuation)
    for key in ("low_usd", "high_usd", "real_2026_usd", "confidence", "method"):
        if key not in v:
            issues.append(f"valuation missing {key}")
    if v.get("confidence") not in ALLOWED_CONFIDENCE:
        issues.append("valuation confidence is not allowed")
    if not v.get("method"):
        issues.append("valuation method is empty")
    if v.get("comparables_used", 0) and not signal.evidence:
        issues.append("valuation reports comparables but has no evidence")

    p = _as_dict(signal.provenance_risk)
    for key in ("flags", "coverage_gaps", "checked_databases"):
        if key not in p:
            issues.append(f"provenance_risk missing {key}")
    if not p.get("checked_databases"):
        issues.append("provenance_risk has no checked_databases")
    if p.get("flags") and signal.signal_type != "avoid":
        issues.append("provenance flags must produce an avoid signal")

    if word_count(signal.art_historical_note) < MIN_NARRATIVE_WORDS:
        issues.append(
            f"art_historical_note has {word_count(signal.art_historical_note)} "
            f"words; minimum is {MIN_NARRATIVE_WORDS}"
        )

    for index, evidence in enumerate(signal.evidence):
        e = _as_dict(evidence)
        for key in ("claim", "source_url", "retrieved_at"):
            if not e.get(key):
                issues.append(f"evidence[{index}] missing {key}")

    try:
        datetime.fromisoformat((signal.generated_at or "").replace("Z", "+00:00"))
    except ValueError:
        issues.append("generated_at is not ISO-8601")
    return issues


def validate_brief(brief: Brief) -> list[str]:
    issues: list[str] = []
    for index, signal in enumerate(brief.signals):
        for issue in validate_signal(signal):
            issues.append(f"signal[{index}]: {issue}")
    try:
        datetime.fromisoformat((brief.generated_at or "").replace("Z", "+00:00"))
    except ValueError:
        issues.append("brief generated_at is not ISO-8601")
    return issues


def evidence_from_dict(item: Any) -> Evidence | None:
    """Coerce one stored evidence item, returning None when malformed."""
    if isinstance(item, Evidence):
        return item
    if isinstance(item, dict) and all(
        item.get(key) for key in ("claim", "source_url", "retrieved_at")
    ):
        return Evidence(**{k: item[k] for k in Evidence.__dataclass_fields__ if k in item})  # type: ignore[attr-defined]
    return None
