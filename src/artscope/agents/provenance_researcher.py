from __future__ import annotations

from artscope.agents.base import Agent, AgentContext
from artscope.evidence import utc_now
from artscope.graph.provenance import audit, screen_provenance_text
from artscope.models import Evidence
from artscope.normalize import normalize_artist
from artscope import public_data
from artscope.sources import getty


class ProvenanceResearcher(Agent):
    name = "provenance_researcher"

    def run(self, ctx: AgentContext) -> dict:
        artist = ctx.query.get("artist", "")
        node_id = f"artist:{normalize_artist(artist)}"
        node = ctx.graph.get_node(node_id)
        checked = ["local_graph", *public_data.checked_databases_for(artist)]
        getty_records: list[dict] = []
        if ctx.config.enable_network and (artist or "").strip():
            getty_result = ctx.state.get("getty_ulan")
            if getty_result is None:
                getty_result = getty.lookup(artist, vocab="ulan", limit=3, config=ctx.config)
                ctx.state["getty_ulan"] = getty_result
            getty_records = getty_result.get("records") or []
            if getty_records:
                checked.append("Getty ULAN (ODC-By, live)")
        public_chain = public_data.provenance_chain(artist)

        if node is None:
            risk = audit(ctx.graph, node_id, checked_databases=checked)
            risk.chain.extend(public_chain)
            ctx.state["provenance"] = risk.to_dict()
            gaps = ctx.state.setdefault("coverage_gaps", [])
            gaps.append(f"provenance: no graph node for artist {artist!r}")
            gaps.extend(public_data.artist_gaps(artist))
            if public_chain:
                gaps.append(
                    "provenance: museum custody text is unstructured; "
                    "human review required before any clean-title claim"
                )
            evidence = ctx.state.setdefault("evidence", [])
            evidence.append(
                Evidence(
                    claim=f"provenance lookup for {artist!r}: no graph node found",
                    source_url="local://graph",
                    retrieved_at=utc_now(),
                    access_status="local_seed",
                )
            )
            evidence.extend(
                Evidence(**entry) for entry in public_data.evidence_for(artist)
            )
            ctx.record(self.name, found=False, flags=len(risk.flags),
                       public_records=len(public_chain))
            return ctx.state

        # Audit the artist node and any artworks linked to it
        risk = audit(ctx.graph, node_id, checked_databases=checked)
        artworks = [
            e["neighbor"]
            for e in ctx.graph.neighbors(node_id, direction="out")
            if e["type"] == "CREATED"
        ]
        for artwork_id in artworks[:10]:
            sub = audit(ctx.graph, artwork_id, checked_databases=["local_graph"])
            risk.flags.extend(sub.flags)
            risk.coverage_gaps.extend(sub.coverage_gaps)
            risk.chain.extend(sub.chain)

        risk.chain.extend(public_chain)
        if public_chain:
            risk.coverage_gaps.append(
                "provenance: museum custody text requires human review"
            )
            for entry in public_chain:
                screened = screen_provenance_text(entry.get("event"))
                risk.flags.extend(screened["flags"])
        risk.flags = sorted(set(risk.flags))
        risk.coverage_gaps = sorted(set(risk.coverage_gaps + public_data.artist_gaps(artist)))

        ctx.state["provenance"] = risk.to_dict()
        evidence = ctx.state.setdefault("evidence", [])
        evidence.append(
            Evidence(
                claim=(
                    f"provenance audit for {artist!r}: "
                    f"{len(risk.flags)} flags, {len(risk.coverage_gaps)} gaps"
                ),
                source_url=(node.props.get("source_url") or "local://graph"),
                retrieved_at=node.props.get("retrieved_at") or utc_now(),
                access_status="local_seed",
            )
        )
        if risk.chain:
            first = risk.chain[0]
            evidence.append(
                Evidence(
                    claim=(
                        f"custody chain for {artist!r}: "
                        f"{len(risk.chain)} recorded event(s)"
                    ),
                    source_url=first.get("source_url") or "local://graph",
                    retrieved_at=node.props.get("retrieved_at") or utc_now(),
                    access_status="local_seed",
                )
            )
        evidence.extend(
            Evidence(**entry) for entry in public_data.evidence_for(artist)
        )
        ctx.record(self.name, found=True, flags=len(risk.flags),
                   gaps=len(risk.coverage_gaps),
                   public_records=len(public_chain))
        return ctx.state
