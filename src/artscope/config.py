from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def _default_home() -> Path:
    return Path(os.environ.get("ARTSCOPE_HOME", Path.home() / ".artscope")).expanduser()


@dataclass
class Config:
    home: Path
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str = "gpt-4o-mini"
    neo4j_uri: str | None = None
    neo4j_user: str = "neo4j"
    neo4j_password: str | None = None
    enable_network: bool = True
    request_timeout: float = 20.0
    user_agent: str = "ArtScope/0.1 (local-first research tool)"
    mcp_servers: list[dict[str, Any]] = field(default_factory=list)

    @property
    def db_path(self) -> Path:
        return self.home / "artscope.db"

    @property
    def runs_dir(self) -> Path:
        return self.home / "runs"

    @property
    def cache_dir(self) -> Path:
        return self.home / "cache"

    def ensure(self) -> "Config":
        self.home.mkdir(parents=True, exist_ok=True)
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        return self


def _mcp_servers() -> list[dict[str, Any]]:
    raw = os.environ.get("ARTSCOPE_MCP_SERVERS")
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if isinstance(parsed, dict):
        parsed = [parsed]
    if not isinstance(parsed, list):
        return []
    servers: list[dict[str, Any]] = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        command = item.get("command")
        if name and isinstance(command, list) and command and all(
            isinstance(part, str) for part in command
        ):
            servers.append({"name": name, "command": command})
    return servers


def load_config() -> Config:
    net = os.environ.get("ARTSCOPE_ENABLE_NETWORK", "1").lower() not in {"0", "false", "no"}
    return Config(
        home=_default_home(),
        llm_base_url=os.environ.get("ARTSCOPE_LLM_BASE_URL") or None,
        llm_api_key=os.environ.get("ARTSCOPE_LLM_API_KEY") or None,
        llm_model=os.environ.get("ARTSCOPE_LLM_MODEL", "gpt-4o-mini"),
        neo4j_uri=os.environ.get("ARTSCOPE_NEO4J_URI") or None,
        neo4j_user=os.environ.get("ARTSCOPE_NEO4J_USER", "neo4j"),
        neo4j_password=os.environ.get("ARTSCOPE_NEO4J_PASSWORD") or None,
        enable_network=net,
        mcp_servers=_mcp_servers(),
    )
