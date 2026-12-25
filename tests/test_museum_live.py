from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from artscope.config import Config
from artscope.sources import museum_live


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


class TestMuseumLive(unittest.TestCase):
    def test_parse_artic_payload_preserves_provenance_and_cc0_metadata(self):
        payload = {
            "config": {"iiif_url": "https://www.artic.edu/iiif/2"},
            "data": [{
                "id": 111628,
                "title": "Nighthawks",
                "artist_display": "Edward Hopper (American, 1882–1967)",
                "date_display": "1942",
                "medium_display": "Oil on canvas",
                "style_titles": ["American Modernism"],
                "provenance_text": "Purchased from the artist by the Art Institute of Chicago, 1942.",
                "exhibition_history": "Chicago, 1942.",
                "image_id": "img-123",
            }],
        }
        records = museum_live.parse_artic_payload(payload, retrieved_at="2026-12-25T12:00:00Z")
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual(rec["id"], "artic-111628")
        self.assertEqual(rec["source_url"], "https://www.artic.edu/artworks/111628")
        self.assertIn("img-123", rec["image_url"])
        self.assertEqual(rec["retrieved_at"], "2026-12-25T12:00:00Z")
        self.assertIn("CC0", rec["license"])

    def test_parse_met_object_extracts_getty_and_wikidata_links(self):
        obj = {
            "objectID": 436535,
            "title": "Wheat Field with Cypresses",
            "artistDisplayName": "Vincent van Gogh",
            "objectDate": "1889",
            "medium": "Oil on canvas",
            "isPublicDomain": True,
            "objectURL": "https://www.metmuseum.org/art/collection/search/436535",
            "constituents": [{
                "constituentULAN_URL": "http://vocab.getty.edu/ulan/500115588",
                "constituentWikidata_URL": "https://www.wikidata.org/wiki/Q5582",
            }],
            "tags": [{"AAT_URL": "http://vocab.getty.edu/aat/300015050"}],
        }
        rec = museum_live.parse_met_object(obj, retrieved_at="2026-12-25T12:00:00Z")
        assert rec is not None
        self.assertEqual(rec["id"], "met-436535")
        self.assertEqual(rec["getty_ulan_urls"], ["http://vocab.getty.edu/ulan/500115588"])
        self.assertEqual(rec["getty_aat_urls"], ["http://vocab.getty.edu/aat/300015050"])
        self.assertEqual(rec["wikidata_urls"], ["https://www.wikidata.org/wiki/Q5582"])

    def test_search_museums_offline_records_named_gaps(self):
        result = museum_live.search_museums("Rembrandt", config=Config(home=".", enable_network=False))
        self.assertEqual(result["records"], [])
        self.assertTrue(any("artic: network disabled" in g for g in result["gaps"]))
        self.assertTrue(any("met: network disabled" in g for g in result["gaps"]))

    def test_search_museums_mocked_live_combines_both_sources(self):
        def fake_urlopen(req, timeout=20):
            url = req.full_url
            if "api.artic.edu" in url:
                return _FakeResponse({"data": [{"id": 1, "title": "AIC Work"}]})
            if "v1.1/search" in url:
                return _FakeResponse({"objectIDs": [42]})
            return _FakeResponse({"objectID": 42, "title": "Met Work"})

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            result = museum_live.search_museums(
                "Example",
                limit=2,
                config=Config(home=".", enable_network=True),
            )
        self.assertEqual(result["counts"], {"artic": 1, "met": 1})
        self.assertEqual(len(result["records"]), 2)
        self.assertEqual(result["gaps"], [])


if __name__ == "__main__":
    unittest.main()
