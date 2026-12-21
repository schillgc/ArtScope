import os
import tempfile
import unittest
from pathlib import Path

from artscope.agents.orchestrator import run_pipeline
from artscope.config import Config


class TestPipeline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.config = Config(home=self.home, enable_network=False)

    def tearDown(self):
        self.tmp.cleanup()

    def _seed(self):
        from artscope.cli import _load_seed
        self.config.ensure()
        return _load_seed(self.config)

    def test_pipeline_runs_end_to_end(self):
        seeded = self._seed()
        self.assertGreater(seeded["nodes"], 0)
        brief, run_id = run_pipeline(
            self.config,
            {"artist": "Hilma af Klint", "window_months": 24, "limit": 50},
        )
        self.assertEqual(len(brief.signals), 1)
        sig = brief.signals[0]
        self.assertIn(sig.signal_type,
                      {"opportunity", "watch", "avoid", "educational_only"})
        self.assertTrue(sig.art_historical_note)
        self.assertTrue((self.home / "runs" / run_id / "manifest.json").is_file())

    def test_unknown_artist_records_gap(self):
        self._seed()
        brief, _ = run_pipeline(
            self.config,
            {"artist": "Nobody At All", "window_months": 24, "limit": 50},
        )
        self.assertTrue(brief.coverage_gaps)


if __name__ == "__main__":
    unittest.main()
