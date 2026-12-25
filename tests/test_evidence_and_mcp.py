from __future__ import annotations

import json
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from artscope.config import Config
from artscope.evidence import EvidenceBundle, verify_bundle
from artscope.sources.base import SearchQuery
from artscope.sources.generic_mcp import GenericMCPAdapter


class TestEvidenceBundleAndMCP(unittest.TestCase):
    def test_verify_bundle_accepts_valid_chain_and_detects_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = EvidenceBundle(Path(tmp), "run-001")
            brief_path = bundle.write_json("brief.json", {"ok": True})
            bundle.write_text("note.txt", "audit trail")
            bundle.finalize({"status": "done"})

            ok = verify_bundle(bundle.dir)
            self.assertTrue(ok["valid"])
            self.assertEqual(ok["checked"], 2)
            self.assertEqual(ok["issues"], [])

            brief_path.write_text(json.dumps({"ok": False}), encoding="utf-8")
            tampered = verify_bundle(bundle.dir)
            self.assertFalse(tampered["valid"])
            self.assertTrue(any("sha256 mismatch" in issue for issue in tampered["issues"]))
            self.assertTrue(any("hash chain mismatch" in issue for issue in tampered["issues"]))

    def test_verify_bundle_rejects_missing_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = verify_bundle(Path(tmp) / "missing")
            self.assertFalse(result["valid"])
            self.assertTrue(result["issues"])

    def test_generic_mcp_adapter_parses_stdio_jsonrpc_lots(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = Path(tmp) / "fake_mcp.py"
            server.write_text(
                textwrap.dedent("""
                    import json, sys
                    for line in sys.stdin:
                        msg = json.loads(line)
                        if msg.get("method") == "initialize":
                            resp = {"jsonrpc": "2.0", "id": msg["id"], "result": {"protocolVersion": "2024-11-05"}}
                        elif msg.get("method") == "tools/call":
                            lots = [{
                                "id": "p-1",
                                "house": "Phillips",
                                "artist": msg["params"]["arguments"]["artist"],
                                "title": "Composition I",
                                "hammer": 12000,
                                "currency": "USD",
                                "source_url": "https://example.org/phillips/p-1",
                            }]
                            resp = {
                                "jsonrpc": "2.0",
                                "id": msg["id"],
                                "result": {"content": [{"type": "text", "text": json.dumps(lots)}]},
                            }
                        else:
                            resp = {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "unknown"}}
                        sys.stdout.write(json.dumps(resp) + "\\n")
                        sys.stdout.flush()
                """).strip(),
                encoding="utf-8",
            )
            adapter = GenericMCPAdapter(
                "phillips_mock",
                [sys.executable, str(server)],
                Config(home=Path(tmp), enable_network=True, request_timeout=5.0),
            )
            result = adapter.search(SearchQuery(artist="Example Artist", limit=5))
            self.assertEqual(len(result.lots), 1)
            self.assertEqual(result.lots[0].house, "Phillips")
            self.assertEqual(result.lots[0].hammer, 12000)
            self.assertEqual(result.lots[0].source_url, "https://example.org/phillips/p-1")


if __name__ == "__main__":
    unittest.main()
