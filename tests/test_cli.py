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

            audit_out = json.loads(run("graph", "audit", "--artwork-id", "artwork:seed-hilma af klint"))
            self.assertIn("checked_databases", audit_out)

            getty_out = json.loads(run("getty", "lookup", "--name", "Rembrandt", "--offline"))
            self.assertEqual(getty_out["access_status"], "blocked")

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
