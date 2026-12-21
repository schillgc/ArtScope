import tempfile
import unittest
from pathlib import Path

from artscope import public_data
from artscope.agents.orchestrator import run_pipeline
from artscope.config import Config


class TestPublicData(unittest.TestCase):
    def test_snapshot_contains_bundled_open_records(self):
        snapshot = public_data.load_snapshot()
        self.assertTrue(snapshot["sources"].get("sources"))
        self.assertTrue(snapshot["artworks"])
        self.assertTrue(snapshot["objects"])
        self.assertTrue(snapshot["entities"])

    def test_records_for_artist(self):
        records = public_data.records_for("Alma Thomas")
        self.assertTrue(records["artworks"])
        self.assertTrue(records["objects"])
        self.assertTrue(records["entities"])
        self.assertEqual(public_data.records_for("Nobody At All"), {
            "artworks": [], "objects": [], "entities": [],
        })

    def test_facts_and_citations_are_real_and_linked(self):
        facts = public_data.facts_paragraph("Alma Thomas")
        self.assertIn("Art Institute of Chicago", facts)
        self.assertIn("Wikidata", facts)
        self.assertIn("Getty ULAN", facts)
        evidence = public_data.evidence_for("Alma Thomas")
        self.assertTrue(evidence)
        self.assertTrue(all(item["source_url"].startswith("http") for item in evidence))
        self.assertTrue(all(item["retrieved_at"] for item in evidence))

    def test_provenance_text_is_not_clean_title(self):
        chain = public_data.provenance_chain("Alma Thomas")
        self.assertEqual(len(chain), 1)
        self.assertFalse(chain[0]["documented"])
        self.assertTrue(chain[0]["source_url"].startswith("http"))
        databases = public_data.checked_databases_for("Alma Thomas")
        self.assertIn("Art Institute of Chicago (CC0)", databases)
        self.assertIn("Wikidata (CC0)", databases)

    def test_pipeline_uses_public_records_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Config(home=Path(tmp) / "home", enable_network=False)
            brief, _ = run_pipeline(
                config,
                {"artist": "Alma Thomas", "window_months": 24, "limit": 50},
            )
        signal = brief.signals[0]
        self.assertIn("Public-record cross-check", signal.art_historical_note)
        self.assertTrue(
            any(
                item.source_url.startswith("http")
                and "artic.edu" in item.source_url
                for item in signal.evidence
            )
        )
        self.assertIn(
            "Art Institute of Chicago (CC0)",
            signal.provenance_risk.checked_databases,
        )
        # A free-text custody record is a review gap, not an avoid signal.
        self.assertNotEqual(signal.signal_type, "avoid")
        self.assertTrue(
            any("human review" in gap for gap in brief.coverage_gaps)
        )


if __name__ == "__main__":
    unittest.main()
