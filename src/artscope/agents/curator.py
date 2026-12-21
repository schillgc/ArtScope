from __future__ import annotations

from artscope.agents.base import Agent, AgentContext
from artscope.graph.ontology import INFLUENCED, RELATED_TO
from artscope.normalize import normalize_artist


class Curator(Agent):
    name = "curator"

    def run(self, ctx: AgentContext) -> dict:
        artist = ctx.query.get("artist", "")
        node_id = f"artist:{normalize_artist(artist)}"
        node = ctx.graph.get_node(node_id)
        candidates: list[dict] = []

        if node is not None:
            seen: set[str] = set()
            for direction in ("out", "in"):
                for edge in ctx.graph.neighbors(node_id, direction=direction):
                    if edge["type"] not in {INFLUENCED, RELATED_TO}:
                        continue
                    neighbor = ctx.graph.get_node(edge["neighbor"])
                    if not neighbor or neighbor.id in seen:
                        continue
                    seen.add(neighbor.id)
                    neighbor_tier = int(neighbor.props.get("tier", 1) or 1)
                    my_tier = int(node.props.get("tier", 1) or 1)
                    if neighbor_tier <= my_tier:
                        candidates.append({
                            "artist": neighbor.label,
                            "tier": neighbor_tier,
                            "edge": edge["type"],
                            "argument": (
                                f"Graph edge {edge['type']} between "
                                f"{node.label} and {neighbor.label}; "
                                f"tier {neighbor_tier} vs seed tier {my_tier}. "
                                f"Basis: {edge['props'].get('basis', 'bundled seed graph')}."
                            ),
                        })

        ctx.state["adjacent_artists"] = candidates
        ctx.record(self.name, candidates=len(candidates))
        return ctx.state
