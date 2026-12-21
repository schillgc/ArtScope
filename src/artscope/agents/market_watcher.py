from __future__ import annotations

from artscope.agents.base import Agent, AgentContext
from artscope.models import Evidence
from artscope.sources.base import SearchQuery
from artscope.sources.registry import build_adapters


class MarketWatcher(Agent):
    name = "market_watcher"

    def run(self, ctx: AgentContext) -> dict:
        query = SearchQuery(
            artist=ctx.query.get("artist"),
            window_months=int(ctx.query.get("window_months", 24)),
            limit=int(ctx.query.get("limit", 50)),
        )
        adapters = build_adapters(ctx.config)

        lots = []
        gaps: list[str] = []
        statuses: dict[str, str] = {}
        for adapter in adapters:
            statuses[adapter.name] = adapter.status().value
            try:
                result = adapter.search(query)
            except Exception as exc:  # noqa: BLE001
                gaps.append(f"{adapter.name}: adapter raised {type(exc).__name__}")
                continue
            lots.extend(result.lots)
            gaps.extend(result.gaps)
            statuses[adapter.name] = result.access_status
            for lot in result.lots:
                ctx.db.upsert_lot(lot.to_dict())

        anomalies: list[dict] = []
        for lot in lots:
            if lot.hammer is None and lot.estimate_low is not None:
                anomalies.append({
                    "lot": lot.id,
                    "type": "passed_in_or_price_hidden",
                    "note": "no realized price; treated as liquidity signal",
                })
            if (
                lot.hammer is not None
                and lot.estimate_high is not None
                and lot.estimate_high > 0
            ):
                gap = (lot.hammer - lot.estimate_high) / lot.estimate_high
                if abs(gap) > 0.40:
                    anomalies.append({
                        "lot": lot.id,
                        "type": "estimate_gap",
                        "gap_pct": round(gap * 100, 1),
                    })

        evidence = [
            Evidence(
                claim=f"{len(lots)} lots retrieved for {ctx.query.get('artist')!r}",
                source_url=lot.source_url,
                retrieved_at=lot.retrieved_at,
                access_status=lot.access_status,
            )
            for lot in lots[:5]
            if lot.source_url
        ]

        ctx.state["lots"] = lots
        ctx.state["coverage_gaps"] = ctx.state.get("coverage_gaps", []) + gaps
        ctx.state["anomalies"] = anomalies
        ctx.state["source_status"] = statuses
        ctx.state["evidence"] = ctx.state.get("evidence", []) + evidence
        ctx.record(self.name, lots=len(lots), gaps=len(gaps),
                   anomalies=len(anomalies))
        return ctx.state
