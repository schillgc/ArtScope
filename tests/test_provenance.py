import tempfile
import unittest
from pathlib import Path

from artscope.graph.provenance import audit, detect_risk_windows
from artscope.graph.store import SQLiteGraphStore


class TestProvenance(unittest.TestCase):
    def test_undocumented_nazi_era_is_flagged(self):
        chain = [{"event": "ACQUIRED_BY", "year": 1940, "documented": False}]
        flags = detect_risk_windows(chain)
        self.assertTrue(any("nazi_era" in f for f in flags))

    def test_documented_transfer_is_not_flagged(self):
        chain = [{"event": "ACQUIRED_BY", "year": 1940, "documented": True}]
        flags = detect_risk_windows(chain)
        self.assertEqual(flags, [])

    def test_custody_gap_detected(self):
        chain = [
            {"event": "ACQUIRED_BY", "year": 1900, "documented": True},
            {"event": "ACQUIRED_BY", "year": 1950, "documented": True},
        ]
        flags = detect_risk_windows(chain)
        self.assertTrue(any("custody_gap" in f for f in flags))

    def test_audit_no_chain_is_gap_not_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SQLiteGraphStore(Path(tmp) / "g.db")
            risk = audit(store, "artwork:missing")
            self.assertEqual(risk.flags, [])
            self.assertTrue(risk.coverage_gaps)
            self.assertNotIn("clean", risk.coverage_gaps)
            store.close()


if __name__ == "__main__":
    unittest.main()
