import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class TestCli(unittest.TestCase):
    def test_offline_end_to_end_commands(self):
        project = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(
                os.environ,
                ARTSCOPE_HOME=str(Path(tmp) / "home"),
                ARTSCOPE_ENABLE_NETWORK="0",
                PYTHONPATH=str(project / "src"),
            )

            def run(*args: str) -> str:
                result = subprocess.run(
                    [sys.executable, "-m", "artscope", *args],
                    cwd=project, env=env, capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                return result.stdout

            self.assertIn("Seeded:", run("init"))
            self.assertIn("network: disabled", run("doctor"))
            self.assertIn("local_seed", run("sources", "status"))
            self.assertIn("market-watch", run("skills", "list"))

            stats = json.loads(run("graph", "stats"))
            self.assertGreater(stats["nodes"], 0)
            self.assertGreater(stats["edges"], 0)

            brief = json.loads(run(
                "research", "artist", "--artist", "Hilma af Klint",
                "--offline", "--json",
            ))
            run_id = brief["run_id"]
            self.assertTrue(brief["signals"])
            self.assertTrue(brief["discoveries"])

            self.assertIn(run_id, run("runs", "list"))
            shown = run("runs", "show", "--run-id", run_id)
            self.assertIn("Adjacent artists", shown)
            self.assertIn("Art history", shown)

            verified = json.loads(run("runs", "verify", "--run-id", run_id))
            self.assertTrue(verified["valid"])

            brief_html = Path(tmp) / "brief.html"
            self.assertIn("exported html brief", run(
                "runs", "export", "--run-id", run_id, "--format", "html", "--output", str(brief_html),
            ))
            self.assertIn("<!doctype html>", brief_html.read_text(encoding="utf-8"))

            audit_out = json.loads(run("graph", "audit", "--artwork-id", "artwork:seed-hilma af klint"))
            self.assertIn("checked_databases", audit_out)

            getty_out = json.loads(run("getty", "lookup", "--name", "Rembrandt", "--offline"))
            self.assertEqual(getty_out["access_status"], "blocked")

            museum_out = json.loads(run("museum", "lookup", "--artist", "Rembrandt", "--offline"))
            self.assertEqual(museum_out["records"], [])

            wl_added = json.loads(run("watchlist", "add", "--artist", "Hilma af Klint", "--max-price", "150000"))
            self.assertEqual(wl_added["artist_key"], "hilma af klint")
            self.assertEqual(len(json.loads(run("watchlist", "list"))), 1)
            self.assertEqual(json.loads(run("watchlist", "scan"))["watchlist_count"], 1)
            digest_html = Path(tmp) / "digest.html"
            self.assertIn("exported html digest", run(
                "watchlist", "digest", "--format", "html", "--output", str(digest_html),
            ))
            self.assertIn("<!doctype html>", digest_html.read_text(encoding="utf-8"))
            self.assertTrue(json.loads(run("watchlist", "remove", "--artist", "Hilma af Klint"))["removed"])

            calc_out = json.loads(run(
                "calc", "breakeven", "--price", "10000",
                "--buyers-premium-pct", "20", "--tax-pct", "10",
                "--seller-commission-pct", "10", "--target-resale", "20000",
            ))
            self.assertEqual(calc_out["total_acquisition_cost_usd"], 13200.0)
            self.assertAlmostEqual(calc_out["breakeven_resale_usd"], 14666.67, places=2)

            high_end_out = json.loads(run("high-end", "--tier", "trophy", "--offline"))
            self.assertEqual(high_end_out["lots"], [])
            self.assertTrue(high_end_out["coverage_gaps"])

            ledger_stats = json.loads(run("ledger", "stats"))
            self.assertEqual(ledger_stats["total_observations"], 0)
            self.assertEqual(json.loads(run("ledger", "changes")), [])

            export_file = Path(tmp) / "ledger.csv"
            self.assertIn("exported 0 observation(s)", run(
                "ledger", "export", "--format", "csv", "--output", str(export_file),
            ))
            self.assertTrue(export_file.is_file())

            self.assertIn(
                "recorded review",
                run("review", "add", "--run-id", run_id, "--decision", "hold"),
            )


if __name__ == "__main__":
    unittest.main()
