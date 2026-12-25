from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from artscope.db import Database
from artscope.watchlist import add_watch

HAS_STREAMLIT = importlib.util.find_spec("streamlit") is not None


@unittest.skipUnless(HAS_STREAMLIT, "streamlit is not installed (pip install 'artscope[ui]')")
class TestNewWebPages(unittest.TestCase):
    def test_watchlist_page_renders_rule_and_cost_calculator(self):
        from streamlit.testing.v1 import AppTest

        page = Path(__file__).resolve().parents[1] / "app_pages" / "watchlist.py"
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            db = Database(home / "artscope.db")
            add_watch(db, "Hilma af Klint", max_price_usd=150_000, min_drop_pct=10)
            db.close()
            with patch.dict(os.environ, {"ARTSCOPE_HOME": str(home)}):
                app = AppTest.from_file(str(page)).run(timeout=15)
                self.assertFalse(app.exception)
                self.assertTrue(any("Hilma af Klint" in item.value for item in app.markdown))
                self.assertEqual(
                    {item.label for item in app.get("download_button")},
                    {"Download Markdown digest", "Download HTML digest", "Download JSON digest"},
                )

    def test_museum_page_renders_offline_search_gracefully(self):
        from streamlit.testing.v1 import AppTest

        page = Path(__file__).resolve().parents[1] / "app_pages" / "museum.py"
        app = AppTest.from_file(str(page)).run(timeout=15)
        self.assertFalse(app.exception)
        app.text_input[0].set_value("Rembrandt")
        app.toggle[0].set_value(True)
        app.button[0].click()
        app.run(timeout=15)
        self.assertFalse(app.exception)
        self.assertTrue(any("network disabled" in item.value for item in app.caption))

    def test_high_end_page_renders_offline_with_gap(self):
        from streamlit.testing.v1 import AppTest

        page = Path(__file__).resolve().parents[1] / "app_pages" / "high_end.py"
        with patch.dict(os.environ, {"ARTSCOPE_ENABLE_NETWORK": "0"}):
            app = AppTest.from_file(str(page)).run(timeout=15)
            self.assertFalse(app.exception)
            self.assertTrue(any("network access is disabled" in item.value for item in app.markdown))


if __name__ == "__main__":
    unittest.main()
