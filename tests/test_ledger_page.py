import importlib.util
from pathlib import Path
from datetime import date
import os
import tempfile
import unittest
from unittest.mock import patch

from artscope.db import Database

HAS_STREAMLIT = importlib.util.find_spec("streamlit") is not None


@unittest.skipUnless(HAS_STREAMLIT, "streamlit is not installed (pip install 'artscope[ui]')")
class TestLedgerPage(unittest.TestCase):
    def test_filters_and_timestamped_evidence_render(self):
        from streamlit.testing.v1 import AppTest

        project = Path(__file__).resolve().parents[1]
        page = project / "app_pages" / "ledger.py"
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            db = Database(home / "artscope.db")
            db.add_ledger_observation({
                "opportunity_key": "klint-work",
                "observed_at": "2026-12-25T12:00:00Z",
                "artist": "Hilma af Klint",
                "title": "The Swan",
                "asking_price_usd": 125000,
                "estimate_low_usd": 90000,
                "estimate_high_usd": 110000,
                "estimate_basis": "published auction estimate midpoints",
                "liquidity": {
                    "indicator": "limited evidence",
                    "basis": "visible comparable records",
                    "visible_realized_count": 1,
                    "estimate_only_count": 2,
                    "hidden_result_count": 0,
                    "available_quantity": 1,
                },
                "anomaly_flags": ["asking_price_differs_from_comparable_estimate_midpoint_over_40pct"],
                "evidence": [{
                    "claim": "Published listing and estimate evidence",
                    "source_url": "https://example.org/klint/lot-1",
                    "retrieved_at": "2026-12-25T11:59:00Z",
                }],
                "source_url": "https://example.org/klint/lot-1",
            })
            db.add_ledger_observation({
                "opportunity_key": "klint-work",
                "observed_at": "2026-12-23T12:00:00Z",
                "artist": "Hilma af Klint",
                "title": "The Swan",
                "asking_price_usd": 140000,
                "estimate_low_usd": 90000,
                "estimate_high_usd": 110000,
                "estimate_basis": "published auction estimate midpoints",
                "liquidity": {"indicator": "limited evidence"},
                "anomaly_flags": ["asking_price_differs_from_comparable_estimate_midpoint_over_40pct"],
                "evidence": [],
                "source_url": "https://example.org/klint/lot-1",
            })
            db.add_ledger_observation({
                "opportunity_key": "other-work",
                "observed_at": "2026-12-24T12:00:00Z",
                "artist": "Other Artist",
                "title": "Untitled",
                "asking_price_usd": 5000,
                "estimate_low_usd": None,
                "estimate_high_usd": None,
                "estimate_basis": "unavailable",
                "liquidity": {"indicator": "unknown"},
                "anomaly_flags": [],
                "evidence": [],
                "source_url": "https://example.org/other/lot-1",
            })
            for index in range(25):
                db.add_ledger_observation({
                    "opportunity_key": f"filler-{index}",
                    "observed_at": f"2026-12-{23 - index % 22:02d}T08:00:00Z",
                    "artist": f"Archive Artist {index}",
                    "title": f"Archive Work {index}",
                    "asking_price_usd": 2000 + index,
                    "estimate_low_usd": None,
                    "estimate_high_usd": None,
                    "estimate_basis": "unavailable",
                    "liquidity": {"indicator": "unknown"},
                    "anomaly_flags": [],
                    "evidence": [],
                    "source_url": f"https://example.org/archive/{index}",
                })
            db.close()

            with patch.dict(os.environ, {"ARTSCOPE_HOME": str(home)}):
                app = AppTest.from_file(str(page)).run(timeout=15)
                self.assertFalse(app.exception)
                self.assertEqual(
                    {item.label for item in app.get("download_button")},
                    {"Export filtered CSV", "Export filtered JSON"},
                )
                page_size = next(item for item in app.selectbox if item.label == "Observations per page")
                page_size.select(10)
                app.run(timeout=15)
                self.assertEqual(
                    sum(1 for item in app.expander if not item.label.startswith("Observed changes")),
                    10,
                )
                self.assertTrue(any("Observed changes (1)" in item.label for item in app.expander))
                self.assertTrue(any("Page 1 of 3" in item.value for item in app.caption))

                app.button(key="ledger_next").click()
                app.run(timeout=15)
                self.assertEqual(
                    sum(1 for item in app.expander if not item.label.startswith("Observed changes")),
                    10,
                )
                self.assertTrue(any("Page 2 of 3" in item.value for item in app.caption))

                app.text_input[0].set_value("Swan")
                app.run(timeout=15)
                self.assertEqual(
                    sum(1 for item in app.expander if not item.label.startswith("Observed changes")),
                    2,
                )
                self.assertTrue(any("Published listing and estimate evidence" in item.value
                                    for item in app.markdown))
                self.assertTrue(any("2026-12-25T11:59:00Z" in item.value
                                    for item in app.markdown))

                anomaly_select = next(item for item in app.selectbox if item.label == "Anomaly")
                anomaly_select.select("asking_price_differs_from_comparable_estimate_midpoint_over_40pct")
                app.run(timeout=15)
                self.assertEqual(
                    sum(1 for item in app.expander if not item.label.startswith("Observed changes")),
                    2,
                )
                self.assertTrue(any("Hilma af Klint" in item.label for item in app.expander))

                app.text_input[0].set_value("")
                anomaly_select = next(item for item in app.selectbox if item.label == "Anomaly")
                anomaly_select.select("All observations")
                date_filter = next(item for item in app.date_input if item.label == "Observed date range")
                date_filter.set_value((date(2026, 12, 25), date(2026, 12, 25)))
                app.run(timeout=15)
                self.assertEqual(len(app.expander), 1)
                self.assertTrue(any("Hilma af Klint" in item.label for item in app.expander))


if __name__ == "__main__":
    unittest.main()

