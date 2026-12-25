from __future__ import annotations

from artscope.agents.base import Agent, AgentContext
from artscope.contract import ensure_narrative, MIN_NARRATIVE_WORDS
from artscope.evidence import utc_now
from artscope.llm.client import LLMClient
from artscope.models import Evidence
from artscope.normalize import normalize_artist
from artscope import public_data
from artscope.sources import getty


def _getty_ulan_result(ctx: AgentContext, artist: str) -> dict:
    """Lookup Getty ULAN once per run when network access is enabled."""
    if "getty_ulan" in ctx.state:
        return ctx.state["getty_ulan"]
    if not ctx.config.enable_network or not (artist or "").strip():
        result = {"records": [], "gaps": []}
        ctx.state["getty_ulan"] = result
        return result
    result = getty.lookup(artist, vocab="ulan", limit=3, config=ctx.config)
    ctx.state["getty_ulan"] = result
    return result


class ArtHistorian(Agent):
    name = "art_historian"

    def run(self, ctx: AgentContext) -> dict:
        artist = ctx.query.get("artist", "")
        node_id = f"artist:{normalize_artist(artist)}"
        node = ctx.graph.get_node(node_id)
        public_facts = public_data.facts_paragraph(artist)

        if node is None:
            gaps = ctx.state.setdefault("coverage_gaps", [])
            gaps.append(f"art_history: no graph node for {artist!r}")
            # Build a narrative from available public facts, padded to contract minimum
            ctx.state["art_historical_note"] = ensure_narrative(
                public_facts or "", artist, gaps
            )
            ctx.state.setdefault("evidence", []).extend(
                Evidence(**entry) for entry in public_data.evidence_for(artist)
            )
            gaps.extend(public_data.artist_gaps(artist))
            # When no graph node exists, also record that art-historical authority
            # is entirely absent (not just sparse)
            if not public_facts:
                gaps.append(
                    f"art_history: no public records found for {artist!r} in "
                    "Art Institute of Chicago or The Met CC0 collections"
                )
            ctx.record(self.name, found=False, source="public_records" if public_facts else "none")
            return ctx.state

        base_narrative = public_facts or ""
        seed_narrative = node.props.get("narrative") or ""
        if seed_narrative:
            base_narrative = (seed_narrative + " " + base_narrative).strip()
        if node.props.get("reception_quote") is None and node.props.get(
            "reception_quote_gap"
        ):
            ctx.state.setdefault("coverage_gaps", []).append(
                f"art_history: {node.props['reception_quote_gap']}"
            )

        llm = LLMClient(ctx.config)
        final_narrative = base_narrative
        if llm.available and base_narrative:
            composed = llm.complete(
                system=(
                    "You are an art historian. Expand the provided facts into a "
                    ">=150 word educational narrative. Do not invent quotes, "
                    "dates, or exhibition names not present in the facts."
                ),
                prompt=(
                    f"Artist: {artist}\nFacts:\n{base_narrative}\n\n"
                    "Write the narrative. If a verbatim reception quote is not "
                    "provided, say so explicitly."
                ),
            )
            if composed:
                final_narrative = composed

        # If LLM was unavailable or no narrative was composed, ensure the
        # final narrative meets the 150-word minimum by appending the method
        # note.  Record a coverage gap so the reader knows the narrative was
        # generated from limited data rather than primary scholarship.
        if not final_narrative.strip() or __import__('artscope.contract').word_count(final_narrative) < MIN_NARRATIVE_WORDS:
            gaps = ctx.state.setdefault("coverage_gaps", [])
            gaps.append(
                f"art_history: narrative below {MIN_NARRATIVE_WORDS} words; "
                "method note appended due to LLM unavailability or sparse facts"
            )
            final_narrative = ensure_narrative(final_narrative, artist, gaps)

        gaps.extend(public_data.artist_gaps(artist))
        getty_result = _getty_ulan_result(ctx, artist)
        getty_records = getty_result.get("records") or []
        if getty_records:
            top_ulan = getty_records[0]
            ulan_note = f"Getty ULAN ({top_ulan['id']}) lists {top_ulan['label']}"
            if top_ulan.get("biography"):
                ulan_note += f": {top_ulan['biography']}"
            base_narrative = f"{base_narrative} {ulan_note}.".strip()
            final_narrative = f"{final_narrative} {ulan_note}.".strip() if final_narrative != base_narrative else base_narrative
        else:
            gaps.extend(getty_result.get("gaps") or [])
        ctx.state["art_historical_note"] = ensure_narrative(final_narrative, artist, gaps)
        evidence = ctx.state.setdefault("evidence", [])
        evidence.append(
            Evidence(
                claim=f"art-historical narrative for {artist!r}",
                source_url=node.props.get("source_url") or "local://graph",
                retrieved_at=node.props.get("retrieved_at") or utc_now(),
                access_status="local_seed",
            )
        )
        evidence.extend(Evidence(**entry) for entry in public_data.evidence_for(artist))
        for rec in getty_records[:2]:
            evidence.append(
                Evidence(
                    claim=f"Getty ULAN authority record for {artist!r}: {rec['label']}",
                    source_url=rec["source_url"],
                    retrieved_at=rec["retrieved_at"],
                    access_status=rec["access_status"],
                )
            )
        ctx.record(self.name, found=True, chars=len(final_narrative),
                   llm=bool(llm.available),
                   public_records=sum(len(v) for v in public_data.records_for(artist).values()))
        return ctx.state
