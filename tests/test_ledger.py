import json
import tempfile
import unittest
from pathlib import Path

from artscope.db import Database
from artscope.ledger import (
    diff_observations,
    export_csv,
    export_json,
    make_observation,
    record_feed,
    summarize_ledger,
)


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
        csv_text = export_csv([observation])
        self.assertIn("estimate_low_usd", csv_text)
        self.assertIn("https://example.org/listing/lot-1", csv_text)
        payload = json.loads(export_json([observation]))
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

    def test_diff_and_summary_detect_price_drop_and_flag_change(self):
        older = make_observation(listing(asking_price_usd=1500), "2026-12-24T12:00:00Z")
        newer = make_observation(
            listing(
                asking_price_usd=1000,
                benchmark={
                    "benchmark_kind": "visible realized prices",
                    "median_estimate_low_usd": 900,
                    "median_estimate_high_usd": 1100,
                    "lot_count": 3,
                    "estimate_count": 0,
                    "hidden_result_count": 0,
                    "source_urls": ["https://example.org/auction/lot-9"],
                    "retrieved_at": "2026-12-25T12:00:00Z",
                },
            ),
            "2026-12-25T12:00:00Z",
        )
        identical = make_observation(listing(id="lot-2", asking_price_usd=500), "2026-12-24T12:00:00Z")
        identical_later = make_observation(listing(id="lot-2", asking_price_usd=500), "2026-12-25T12:00:00Z")

        observations = [newer, older, identical_later, identical]
        changes = diff_observations(observations)
        self.assertEqual(len(changes), 1)
        delta = changes[0]
        self.assertEqual(delta["opportunity_key"], "lot-1")
        self.assertEqual(delta["asking_delta_usd"], -500.0)
        self.assertAlmostEqual(delta["asking_delta_pct"], -33.33, places=2)
        self.assertEqual(delta["cleared_anomaly_flags"], [
            "asking_price_differs_from_comparable_estimate_midpoint_over_40pct",
        ])
        self.assertEqual(delta["previous_liquidity"], "limited evidence")
        self.assertEqual(delta["liquidity"], "stronger evidence")

        summary = summarize_ledger(observations)
        self.assertEqual(summary["total_observations"], 4)
        self.assertEqual(summary["unique_opportunities"], 2)
        self.assertEqual(summary["detected_changes"], 1)
        self.assertEqual(summary["price_drops"], 1)
        self.assertEqual(summary["price_increases"], 0)
        self.assertEqual(summary["liquidity_breakdown"]["stronger evidence"], 1)


if __name__ == "__main__":
    unittest.main()
