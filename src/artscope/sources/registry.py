from __future__ import annotations

from artscope.config import Config
from artscope.sources.base import SourceAdapter
from artscope.sources.christies import ChristiesSource
from artscope.sources.generic_mcp import GenericMCPAdapter
from artscope.sources.local_samples import LocalSeedSource
from artscope.sources.sothebys import SothebysSource


def build_adapters(config: Config) -> list[SourceAdapter]:
    adapters: list[SourceAdapter] = [LocalSeedSource()]
    if config.enable_network:
        adapters.extend([SothebysSource(config), ChristiesSource(config)])
        for server in config.mcp_servers:
            adapters.append(
                GenericMCPAdapter(server["name"], server["command"], config)
            )
    return adapters
