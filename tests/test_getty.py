from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from artscope.config import Config
from artscope.sources import getty


class _FakeResponse:
    def __init__(self, body: dict, status: int = 200):
        self._bytes = json.dumps(body).encode("utf-8")
        self.status = status

    def read(self) -> bytes:
        return self._bytes

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *args) -> None:
        return None


class TestGettySource(unittest.TestCase):
    def test_build_sparql_query_escapes_and_validates(self):
        query = getty.build_sparql_query('Rembrandt "van Rijn"', vocab="ulan", limit=50)
        self.assertIn("http://vocab.getty.edu/ulan/", query)
        self.assertIn(r'Rembrandt \"van Rijn\"', query)
        self.assertIn("LIMIT 25", query)
        with self.assertRaises(ValueError):
            getty.build_sparql_query("test", vocab="invalid")

    def test_parse_sparql_bindings_deduplicates_and_preserves_provenance(self):
        payload = {
            "results": {
                "bindings": [
                    {
                        "subject": {"value": "http://vocab.getty.edu/ulan/500011051"},
                        "label": {"value": "Rembrandt van Rijn"},
                        "bio": {"value": "Dutch painter, 1606-1669"},
                    },
                    {
                        "subject": {"value": "http://vocab.getty.edu/ulan/500011051"},
                        "label": {"value": "Duplicate row"},
                    },
                ]
            }
        }
        records = getty.parse_sparql_bindings(
            payload, vocab="ulan", retrieved_at="2026-12-25T12:00:00Z"
        )
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["id"], "500011051")
        self.assertEqual(records[0]["vocabulary"], "ULAN")
        self.assertEqual(records[0]["source_url"], "http://vocab.getty.edu/ulan/500011051")
        self.assertEqual(records[0]["retrieved_at"], "2026-12-25T12:00:00Z")

    def test_lookup_offline_records_gap_without_network(self):
        result = getty.lookup("Rembrandt", config=Config(home=".", enable_network=False))
        self.assertEqual(result["records"], [])
        self.assertEqual(result["access_status"], "blocked")
        self.assertTrue(any("network disabled" in gap for gap in result["gaps"]))

    def test_lookup_mocked_http_success(self):
        fake = _FakeResponse({
            "results": {
                "bindings": [{
                    "subject": {"value": "http://vocab.getty.edu/aat/300015050"},
                    "label": {"value": "oil paint (paint)"},
                    "scopeNote": {"value": "Paint using drying oil."},
                }]
            }
        })
        with patch("urllib.request.urlopen", return_value=fake):
            result = getty.lookup(
                "oil paint",
                vocab="aat",
                config=Config(home=".", enable_network=True),
            )
        self.assertEqual(len(result["records"]), 1)
        self.assertEqual(result["records"][0]["id"], "300015050")
        self.assertEqual(result["gaps"], [])


if __name__ == "__main__":
    unittest.main()
