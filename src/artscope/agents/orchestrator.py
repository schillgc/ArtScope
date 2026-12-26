from __future__ import annotations

import time
import uuid
from typing import Any

from artscope.agents.art_historian import ArtHistorian
from artscope.agents.base import AgentContext
from artscope.agents.curator import Curator
from artscope.agents.market_watcher import MarketWatcher
from artscope.agents.provenance_researcher import ProvenanceResearcher
from artscope.agents.valuation_analyst import ValuationAnalyst, _investment_tier
from artscope.config import Config
from artscope.contract import evidence_from_dict, validate_signal
from artscope.db import Database
from artscope.evidence import EvidenceBundle, utc_now
from artscope.graph.store import get_graph_store
from artscope.models import Brief, Evidence, ProvenanceRisk, Signal, Valuation


def _now() -> str:
    return utc_now()


def _new_run_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]


def run_pipeline(
    config: Config,
    query: dict[str, Any],
    persist: bool = True,
) -> tuple[Brief, str]:
    config.ensure()
    db = Database(config.db_path)
    graph = get_graph_store(config.db_path)
    run_id = _new_run_id()

    db.start_run(run_id, _now(), query)
    ctx = AgentContext(config=config, db=db, graph=graph, run_id=run_id, query=query)

    from artscope.acquisition import AcquisitionRadarAgent

    pipeline = [
        MarketWatcher(),
        ProvenanceResearcher(),
        ValuationAnalyst(),
        ArtHistorian(),
        Curator(),
        AcquisitionRadarAgent(),
    ]

    errors: list[str] = []
    for agent in pipeline:
        try:
            agent.run(ctx)
        except Exception as exc:  # noqa: BLE001 - degrade, never abandon the run
            message = f"{agent.name}: {type(exc).__name__}: {exc}"
            errors.append(message)
            ctx.record(agent.name, error=message)
            ctx.state.setdefault("coverage_gaps", []).append(
                f"{agent.name}: failed with {type(exc).__name__}"
            )

    valuation = Valuation(**ctx.state.get("valuation", {}))
    provenance = ProvenanceRisk(**ctx.state.get("provenance", {}))

    signal_type = _decide_signal(valuation, provenance)

    raw_evidence = ctx.state.get("evidence", [])
    evidence = [item for item in (
        evidence_from_dict(entry) for entry in raw_evidence
    ) if item is not None]
    if len(evidence) != len(raw_evidence):
        ctx.state.setdefault("coverage_gaps", []).append(
            "orchestrator: malformed evidence entries were dropped"
        )

    now = _now()
    signal = Signal(
        entity={
            "artist": query.get("artist"),
            "title": None,
            "year": None,
        },
        signal_type=signal_type,
        valuation=valuation,
        provenance_risk=provenance,
        art_historical_note=ctx.state.get("art_historical_note", ""),
        evidence=evidence,
        agent_role="orchestrator",
        generated_at=now,
        confidence=valuation.confidence,
    )

    coverage_gaps = list(ctx.state.get("coverage_gaps", []))
    coverage_gaps.extend(f"contract: {issue}" for issue in validate_signal(signal))
    brief = Brief(
        run_id=run_id,
        query=query,
        signals=[signal],
        coverage_gaps=sorted(set(coverage_gaps)),
        trace=ctx.trace,
        discoveries=ctx.state.get("adjacent_artists", []),
        acquisition_radar=ctx.state.get("acquisition_radar", {}),
        generated_at=now,
    )

    status = "partial" if errors else "done"
    if persist:
        bundle = EvidenceBundle(config.runs_dir, run_id)
        bundle.write_json("brief.json", brief.to_dict())
        bundle.write_json("lots.json", [l.to_dict() for l in ctx.state.get("lots", [])])
        bundle.write_json(
            "acquisition.json", ctx.state.get("acquisition_radar", {})
        )
        bundle.write_json("state.json", {
            "anomalies": ctx.state.get("anomalies", []),
            "adjacent_artists": ctx.state.get("adjacent_artists", []),
            "source_status": ctx.state.get("source_status", {}),
            "errors": errors,
        })
        bundle.finalize({"query": query, "signal_type": signal_type, "status": status})

        db.add_opportunity(
            run_id, signal.entity, signal_type, signal.confidence,
            signal.to_dict(), now,
        )
        if valuation.point_usd is not None and evidence:
            db.add_claims(run_id, [
                {
                    "subject": query.get("artist"),
                    "predicate": "has_valuation",
                    "object": str(valuation.point_usd),
                    "status": "asserted",
                    "attribution": "valuation_analyst",
                    "evidence_url": evidence[0].source_url,
                    "retrieved_at": evidence[0].retrieved_at,
                    "confidence": {"high": 0.8, "medium": 0.5, "low": 0.2}.get(
                        valuation.confidence, 0.2
                    ),
                }
            ])

    db.finish_run(run_id, now, status)
    db.close()
    graph.close()
    return brief, run_id


def _decide_signal(valuation: Valuation, provenance: ProvenanceRisk) -> str:
    investment_tier = _investment_tier(valuation.confidence, valuation.comparables_used)
    if provenance.flags:
        return "avoid"
    if valuation.point_usd is None:
        return "educational_only"
    if investment_tier == "high":
        return "opportunity"
    if investment_tier == "watch":
        return "watch"
    return "educational_only"
