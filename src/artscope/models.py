from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any


def _known_kwargs(cls: type, data: dict[str, Any]) -> dict[str, Any]:
    known = set(getattr(cls, "__dataclass_fields__", {}))
    return {key: value for key, value in data.items() if key in known}


@dataclass
class Evidence:
    claim: str
    source_url: str
    retrieved_at: str
    access_status: str = "public_access"

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Evidence":
        return cls(**_known_kwargs(cls, d))


@dataclass
class Lot:
    id: str
    house: str
    artist: str
    title: str
    year: str | None = None
    medium: str | None = None
    estimate_low: float | None = None
    estimate_high: float | None = None
    hammer: float | None = None
    currency: str = "USD"
    sale_date: str | None = None
    sale_title: str | None = None
    lot_number: str | None = None
    source_url: str = ""
    retrieved_at: str = ""
    access_status: str = "public_access"
    synthetic: bool = False
    size_cm: float | None = None
    unique: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Lot":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in d.items() if k in known})


@dataclass
class Valuation:
    low_usd: float | None = None
    high_usd: float | None = None
    point_usd: float | None = None
    real_2026_usd: bool = True
    confidence: str = "low"
    method: str = ""
    comparables_used: int = 0
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Valuation":
        return cls(**_known_kwargs(cls, d))


@dataclass
class ProvenanceRisk:
    flags: list[str] = field(default_factory=list)
    coverage_gaps: list[str] = field(default_factory=list)
    checked_databases: list[str] = field(default_factory=list)
    chain: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ProvenanceRisk":
        return cls(**_known_kwargs(cls, d))


@dataclass
class Signal:
    entity: dict[str, Any]
    signal_type: str = "educational_only"
    valuation: Valuation = field(default_factory=Valuation)
    provenance_risk: ProvenanceRisk = field(default_factory=ProvenanceRisk)
    art_historical_note: str = ""
    evidence: list[Evidence] = field(default_factory=list)
    agent_role: str = "orchestrator"
    generated_at: str = ""
    confidence: str = "low"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["valuation"] = self.valuation.to_dict()
        d["provenance_risk"] = self.provenance_risk.to_dict()
        d["evidence"] = [asdict(e) for e in self.evidence]
        return d

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, default=str)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Signal":
        data = dict(d)
        data["valuation"] = Valuation.from_dict(data.get("valuation") or {})
        data["provenance_risk"] = ProvenanceRisk.from_dict(
            data.get("provenance_risk") or {}
        )
        data["evidence"] = [
            Evidence.from_dict(e) for e in (data.get("evidence") or [])
            if isinstance(e, dict) and e.get("source_url") and e.get("retrieved_at")
        ]
        return cls(**_known_kwargs(cls, data))


@dataclass
class Brief:
    run_id: str
    query: dict[str, Any]
    signals: list[Signal] = field(default_factory=list)
    coverage_gaps: list[str] = field(default_factory=list)
    trace: list[dict[str, Any]] = field(default_factory=list)
    discoveries: list[dict[str, Any]] = field(default_factory=list)
    acquisition_radar: dict[str, Any] = field(default_factory=dict)
    generated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "query": self.query,
            "signals": [s.to_dict() for s in self.signals],
            "coverage_gaps": self.coverage_gaps,
            "trace": self.trace,
            "discoveries": self.discoveries,
            "acquisition_radar": self.acquisition_radar,
            "generated_at": self.generated_at,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Brief":
        return cls(
            run_id=d.get("run_id", "unknown"),
            query=d.get("query") or {},
            signals=[Signal.from_dict(s) for s in (d.get("signals") or [])],
            coverage_gaps=list(d.get("coverage_gaps") or []),
            trace=list(d.get("trace") or []),
            discoveries=list(d.get("discoveries") or []),
            acquisition_radar=(
                d.get("acquisition_radar")
                if isinstance(d.get("acquisition_radar"), dict)
                else {}
            ),
            generated_at=d.get("generated_at", ""),
        )
