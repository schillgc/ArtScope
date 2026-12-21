from __future__ import annotations

__all__ = ["run_pipeline"]


def __getattr__(name: str):
    if name == "run_pipeline":
        from artscope.agents.orchestrator import run_pipeline

        return run_pipeline
    raise AttributeError(name)
