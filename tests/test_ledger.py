from pathlib import Path
import tempfile
import unittest
import json

from artscope.db import Database
from artscope.ledger import make_observation, record_feed
from ui.data import ledger_export_csv, ledger_export_json


def listing(**overrides):
    item = {
        "id": "lot-1",
        "artist": "Example Artist",
        "title": "Example Work",
        "asking_price_usd": 1500,
        "source_url": "https://example.org/listing/lot-1",
        "retrieved_at": "2026-12-25T12:00:00Z",
        "available_quantity": 1,
        "benchmark": {
            "benchmark_kind": "published auction estimate midpoints",
            "median_estimate_usd": 1000,
            "median_estimate_low_usd": 800,
            "median_estimate_high_usd": 1200,
            "estimate_count": 2,
            "lot_count": 0,
            "hidden_result_count": 1,
            "source_urls": ["https://example.org/auction/lot-8"],
            "retrieved_at": "2026-12-25T12:00:00Z",
        },
    }
    item.update(overrides)
    return item


class TestOpportunityLedger(unittest.TestCase):
    def test_filtered_exports_preserve_audit_evidence(self):
        observation = make_observation(listing(), "2026-12-25T12:01:00Z")
        csv_text = ledger_export_csv([observation])
        self.assertIn("estimate_low_usd", csv_text)
        self.assertIn("https://example.org/listing/lot-1", csv_text)
        payload = json.loads(ledger_export_json([observation]))
        self.assertEqual(payload[0]["observed_at"], "2026-12-25T12:01:00Z")
        self.assertTrue(payload[0]["evidence"])

    def test_observation_captures_band_evidence_liquidity_and_anomaly(self):
        observation = make_observation(listing(), "2026-12-25T12:01:00Z")
        self.assertEqual(observation["observed_at"], "2026-12-25T12:01:00Z")
        self.assertEqual(observation["estimate_low_usd"], 800)
        self.assertEqual(observation["estimate_high_usd"], 1200)
        self.assertEqual(observation["liquidity"]["hidden_result_count"], 1)
        self.assertGreaterEqual(len(observation["evidence"]), 2)
        self.assertIn(
            "asking_price_differs_from_comparable_estimate_midpoint_over_40pct",
            observation["anomaly_flags"],
        )

    def test_ledger_is_rolling_and_flags_repeated_passed_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "artscope.db")
            passed = listing(sale_status="passed_in")
            feed = {"listings": [passed]}
            self.assertEqual(record_feed(db, feed, "2026-12-25T12:00:00Z"), 1)
            self.assertEqual(record_feed(db, feed, "2026-12-26T12:00:00Z"), 1)
            rows = db.list_ledger_observations("lot-1")
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["observed_at"], "2026-12-26T12:00:00Z")
            self.assertIn("repeated_passed_in_lot", rows[0]["anomaly_flags"])
            db.close()


if __name__ == "__main__":
    unittest.main()
