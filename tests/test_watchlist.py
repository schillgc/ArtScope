from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from artscope.db import Database
from artscope.ledger import make_observation
from artscope.watchlist import add_watch, remove_watch, scan_alerts


class TestWatchlist(unittest.TestCase):
    def test_watchlist_crud_and_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "artscope.db")
            entry = add_watch(db, "Hilma af Klint", max_price_usd=150_000, min_drop_pct=10, note="core")
            self.assertEqual(entry["artist_key"], "hilma af klint")
            self.assertEqual(len(db.list_watchlist()), 1)
            add_watch(db, "Hilma af Klint", max_price_usd=120_000, min_drop_pct=15)
            rows = db.list_watchlist()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["max_price_usd"], 120_000)
            with self.assertRaises(ValueError):
                add_watch(db, "   ")
            with self.assertRaises(ValueError):
                add_watch(db, "Rembrandt", max_price_usd=-5)
            self.assertTrue(remove_watch(db, "Hilma af Klint"))
            self.assertEqual(db.list_watchlist(), [])
            db.close()

    def test_scan_alerts_detects_ceiling_drop_and_new_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "artscope.db")
            add_watch(db, "Hilma af Klint", max_price_usd=110_000, min_drop_pct=10)
            older = make_observation({
                "id": "klint-1",
                "artist": "Hilma af Klint",
                "title": "The Swan",
                "asking_price_usd": 140_000,
                "source_url": "https://example.org/klint/1",
                "retrieved_at": "2026-12-24T12:00:00Z",
                "benchmark": {"median_estimate_low_usd": 120_000, "median_estimate_high_usd": 160_000},
            }, observed_at="2026-12-24T12:00:00Z")
            newer = make_observation({
                "id": "klint-1",
                "artist": "Hilma af Klint",
                "title": "The Swan",
                "asking_price_usd": 100_000,
                "sale_status": "passed_in",
                "source_url": "https://example.org/klint/1",
                "retrieved_at": "2026-12-25T12:00:00Z",
                "benchmark": {"median_estimate_low_usd": 120_000, "median_estimate_high_usd": 160_000},
            }, observed_at="2026-12-25T12:00:00Z")
            db.add_ledger_observation(older)
            db.add_ledger_observation(newer)

            result = scan_alerts(db)
            kinds = {alert["kind"] for alert in result["alerts"]}
            self.assertIn("at_or_below_max_price", kinds)
            self.assertIn("price_drop", kinds)
            self.assertIn("anomaly_flag", kinds)
            self.assertIn("new_anomaly_flag", kinds)
            db.close()


if __name__ == "__main__":
    unittest.main()
