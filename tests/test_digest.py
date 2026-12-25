from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from artscope.db import Database
from artscope.digest import (
    build_digest,
    render_digest_html,
    render_digest_json,
    render_digest_markdown,
)
from artscope.ledger import make_observation
from artscope.watchlist import add_watch


class TestDigest(unittest.TestCase):
    def test_digest_formats_and_escapes_html(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(Path(tmp) / "artscope.db")
            add_watch(db, "Artist <script>", max_price_usd=100_000, min_drop_pct=5)
            db.add_ledger_observation(make_observation({
                "id": "w-1",
                "artist": "Artist <script>",
                "title": "Untitled <b>1</b>",
                "asking_price_usd": 90_000,
                "source_url": "https://example.org/w/1",
                "retrieved_at": "2026-12-25T12:00:00Z",
                "benchmark": {"median_estimate_low_usd": 80_000, "median_estimate_high_usd": 100_000},
            }, observed_at="2026-12-25T12:00:00Z"))
            digest = build_digest(db)
            db.close()

        md = render_digest_markdown(digest)
        self.assertIn("# ArtScope Market Intelligence Digest", md)
        self.assertIn("at_or_below_max_price", md)

        html_out = render_digest_html(digest)
        self.assertIn("<!doctype html>", html_out)
        self.assertNotIn("<script>", html_out)
        self.assertIn("&lt;script&gt;", html_out)
        self.assertNotIn("<b>1</b>", html_out)

        parsed = json.loads(render_digest_json(digest))
        self.assertEqual(parsed["summary"]["total_observations"], 1)
        self.assertEqual(len(parsed["alerts"]), 1)


if __name__ == "__main__":
    unittest.main()
