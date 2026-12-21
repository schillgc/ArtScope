import json
import tempfile
import unittest
from pathlib import Path

from artscope.agents.orchestrator import run_pipeline
from artscope.cli import _load_seed
from artscope.config import Config
from artscope.contract import MIN_NARRATIVE_WORDS, ensure_narrative, validate_brief
from artscope.evidence import utc_now
from artscope.models import Brief, Evidence, ProvenanceRisk, Signal, Valuation
from artscope.paths import data_dir


class TestContract(unittest.TestCase):
    def test_short_narrative_is_padded_without_inventing_facts(self):
        gaps: list[str] = []
        text = ensure_narrative("A very short note.", "Test Artist", gaps)
        self.assertGreaterEqual(len(text.split()), MIN_NARRATIVE_WORDS)
        self.assertTrue(any("below" in gap for gap in gaps))
        self.assertIn("no verbatim critical reception has been invented", text.lower())

    def test_validate_signal_requires_evidence_and_note_length(self):
        signal = Signal(
            entity={"artist": "A", "title": None, "year": None},
            signal_type="watch",
            valuation=Valuation(
                low_usd=1, high_usd=2, point_usd=1.5,
                method="test", comparables_used=1,
            ),
            provenance_risk=ProvenanceRisk(checked_databases=["local_graph"]),
            art_historical_note="too short",
            generated_at=utc_now(),
        )
        issues = validate_brief(Brief(run_id="r", query={}, signals=[signal]))
        self.assertTrue(any("art_historical_note" in i for i in issues))
        self.assertTrue(any("evidence" in i for i in issues))

        signal.art_historical_note = " ".join(["word"] * (MIN_NARRATIVE_WORDS + 1))
        signal.evidence = [Evidence(
            claim="price", source_url="local://test", retrieved_at=utc_now(),
        )]
        self.assertEqual(
            validate_brief(Brief(
                run_id="r", query={}, signals=[signal], generated_at=utc_now(),
            )),
            [],
        )

    def test_pipeline_output_satisfies_contract_and_keeps_nominal_lots(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            config = Config(home=home, enable_network=False)
            config.ensure()
            seeded = _load_seed(config)
            self.assertGreater(seeded["edges"], 0)

            brief, run_id = run_pipeline(
                config,
                {"artist": "Hilma af Klint", "window_months": 24, "limit": 50},
            )
            self.assertEqual(validate_brief(brief), [])
            signal = brief.signals[0]
            self.assertGreaterEqual(
                len(signal.art_historical_note.split()), MIN_NARRATIVE_WORDS
            )
            self.assertTrue(signal.provenance_risk.chain)
            self.assertTrue(brief.discoveries)

            saved_lots = json.loads(
                (home / "runs" / run_id / "lots.json").read_text(encoding="utf-8")
            )
            seed_lots = [
                lot for lot in json.loads(
                    (data_dir() / "sample_lots.json").read_text(encoding="utf-8")
                )
                if lot["artist"] == "Hilma af Klint"
            ]
            self.assertEqual(
                [l["hammer"] for l in saved_lots],
                [l["hammer"] for l in seed_lots],
            )


if __name__ == "__main__":
    unittest.main()
