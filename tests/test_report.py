from __future__ import annotations

import unittest

from artscope.models import Brief, Evidence, ProvenanceRisk, Signal, Valuation
from artscope.report import render_html, render_markdown


def _sample_brief() -> Brief:
    sig = Signal(
        entity={"artist": "Artist <script>", "title": "Work", "year": "1950"},
        signal_type="watch",
        valuation=Valuation(
            point_usd=100_000,
            low_usd=80_000,
            high_usd=120_000,
            confidence="medium",
            method="hedonic+comps",
            comparables_used=3,
            notes=["test note"],
        ),
        provenance_risk=ProvenanceRisk(
            flags=["custody_gap: 25 years"],
            coverage_gaps=["unverified gap"],
            checked_databases=["local_graph", "Getty ULAN (ODC-By, live)"],
            chain=[{
                "year": 1950,
                "event": "ACQUIRED_BY",
                "party": "Estate",
                "documented": True,
                "synthetic": False,
                "source_url": "https://example.org/prov/1",
            }],
        ),
        art_historical_note="Educational narrative with <b>no raw html</b>.",
        evidence=[Evidence(
            claim="Auction result",
            source_url="https://example.org/lot/1",
            retrieved_at="2026-12-25T12:00:00Z",
        )],
        agent_role="orchestrator",
        generated_at="2026-12-25T12:00:00Z",
        confidence="medium",
    )
    return Brief(
        run_id="run-test-01",
        query={"artist": "Artist <script>"},
        signals=[sig],
        coverage_gaps=["gap one"],
        discoveries=[{"artist": "Peer Artist", "tier": 2, "argument": "Shared movement"}],
        generated_at="2026-12-25T12:00:00Z",
    )


class TestReportRendering(unittest.TestCase):
    def test_markdown_includes_custody_chain_table(self):
        md = render_markdown(_sample_brief())
        self.assertIn("### Custody chain", md)
        self.assertIn("| 1950 | ACQUIRED_BY | Estate | yes | no |", md)

    def test_html_is_self_contained_and_escapes_untrusted_text(self):
        rendered = render_html(_sample_brief())
        self.assertIn("<!doctype html>", rendered)
        self.assertNotIn("<script>", rendered)
        self.assertIn("&lt;script&gt;", rendered)
        self.assertNotIn("<b>no raw html</b>", rendered)
        self.assertIn("custody_gap: 25 years", rendered)
        self.assertIn("Getty ULAN (ODC-By, live)", rendered)
        self.assertIn("$100,000", rendered)


if __name__ == "__main__":
    unittest.main()
