from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class AgentContext:
    config: Any
    db: Any
    graph: Any
    run_id: str
    query: dict[str, Any]
    state: dict[str, Any] = field(default_factory=dict)
    trace: list[dict[str, Any]] = field(default_factory=list)

    def record(self, agent: str, **data: Any) -> None:
        self.trace.append({"agent": agent, **data})


class Agent:
    name = "agent"

    def run(self, ctx: AgentContext) -> dict[str, Any]:  # pragma: no cover
        raise NotImplementedError
