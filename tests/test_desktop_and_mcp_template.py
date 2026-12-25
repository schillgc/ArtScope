from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from artscope.agents.art_historian import ArtHistorian
from artscope.agents.base import AgentContext
from artscope.agents.provenance_researcher import ProvenanceResearcher
from artscope.config import Config
from artscope.db import Database
from artscope.desktop import format_ledger_summary, format_watchlist_report
from artscope.graph.store import get_graph_store
from artscope.sources.base import SearchQuery
from artscope.sources.generic_mcp import GenericMCPAdapter
from artscope.watchlist import add_watch


class TestDesktopGettyIntegrationAndTemplate(unittest.TestCase):
    def test_desktop_helpers_work_headless(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Config(home=Path(tmp))
            self.assertIn("not created yet", format_ledger_summary(cfg))
            self.assertIn("not created yet", format_watchlist_report(cfg))
            db = Database(cfg.db_path)
            add_watch(db, "Rembrandt", max_price_usd=50_000)
            db.close()
            self.assertIn("Rembrandt", format_watchlist_report(cfg))
            self.assertIn("Observations: 0", format_ledger_summary(cfg))

    def test_agents_share_single_getty_ulan_lookup_when_online(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Config(home=Path(tmp), enable_network=True).ensure()
            db = Database(cfg.db_path)
            graph = get_graph_store(cfg.db_path)
            graph.upsert_node("artist:rembrandt", "Artist", "Rembrandt", {"narrative": "Dutch master."})
            ctx = AgentContext(config=cfg, db=db, graph=graph, run_id="r1", query={"artist": "Rembrandt"})
            fake = {
                "records": [{
                    "id": "500011051",
                    "vocabulary": "ULAN",
                    "label": "Rembrandt van Rijn",
                    "biography": "Dutch painter and etcher, 1606-1669.",
                    "source_url": "http://vocab.getty.edu/ulan/500011051",
                    "retrieved_at": "2026-12-25T12:00:00Z",
                    "access_status": "public_access",
                }],
                "gaps": [],
            }
            with patch("artscope.sources.getty.lookup", return_value=fake) as mock_lookup:
                ProvenanceResearcher().run(ctx)
                ArtHistorian().run(ctx)
            self.assertEqual(mock_lookup.call_count, 1)
            self.assertIn("Getty ULAN (ODC-By, live)", ctx.state["provenance"]["checked_databases"])
            self.assertIn("500011051", ctx.state["art_historical_note"])
            self.assertTrue(any(ev.source_url == "http://vocab.getty.edu/ulan/500011051" for ev in ctx.state["evidence"]))
            db.close()
            graph.close()

    def test_example_mcp_phillips_server_round_trip(self):
        project = Path(__file__).resolve().parents[1]
        template = project / "examples" / "mcp_phillips_server.py"
        with tempfile.TemporaryDirectory() as tmp:
            lots_file = Path(tmp) / "lots.json"
            lots_file.write_text(json.dumps([
                {
                    "id": "ph-1",
                    "house": "Phillips",
                    "artist": "Tracey Emin",
                    "title": "Study",
                    "hammer": 18000,
                    "currency": "USD",
                    "source_url": "https://example.org/phillips/ph-1",
                },
                {
                    "id": "ph-2",
                    "house": "Phillips",
                    "artist": "Other Artist",
                    "title": "Ignore",
                    "hammer": 5000,
                    "currency": "USD",
                    "source_url": "https://example.org/phillips/ph-2",
                },
            ]), encoding="utf-8")
            adapter = GenericMCPAdapter(
                "phillips_template",
                [sys.executable, str(template), str(lots_file)],
                Config(home=Path(tmp), enable_network=True, request_timeout=5.0),
            )
            result = adapter.search(SearchQuery(artist="Tracey Emin", limit=10))
            self.assertEqual(len(result.lots), 1)
            self.assertEqual(result.lots[0].house, "Phillips")
            self.assertEqual(result.lots[0].hammer, 18000)


if __name__ == "__main__":
    unittest.main()
