from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from artscope.config import Config
from artscope.high_end import (
    _score_high_end,
    load_high_end_auctions,
    tier_for_estimate,
)


class TestHighEndAuctions(unittest.TestCase):
    def test_tier_classification(self):
        self.assertEqual(tier_for_estimate(None), "Unestimated")
        self.assertEqual(tier_for_estimate(50_000), "Under $100k")
        self.assertEqual(tier_for_estimate(250_000), "High-end ($100k+)")
        self.assertEqual(tier_for_estimate(750_000), "Major ($500k+)")
        self.assertEqual(tier_for_estimate(2_500_000), "Blue-chip ($1M+)")
        self.assertEqual(tier_for_estimate(18_000_000), "Trophy ($10M+)")

    def test_price_neutral_scoring_rewards_authority_and_transparency(self):
        score, breakdown, signal, confidence = _score_high_end(
            authority={
                "exact": "yes",
                "art_role": "yes",
                "description": "Spanish painter",
                "url": "https://www.wikidata.org/wiki/Q5593",
            },
            has_estimate_usd=True,
            has_realized=True,
            source_url="https://www.sothebys.com/en/buy/auction/2026/lot/1",
            fx_date="2026-12-24",
            department="Impressionist & Modern Art",
            auction_name="Masterpieces Evening Sale",
            auction_location="London",
            auction_date="2026-06-24T17:00Z",
            art_type="Painting",
            auction_type="Live",
        )
        self.assertEqual(score, 100.0)
        self.assertEqual(round(sum(breakdown.values()), 1), score)
        self.assertEqual(signal, "opportunity")
        self.assertEqual(confidence, "medium")

    def test_offline_records_named_gap(self):
        feed = load_high_end_auctions(
            {"tier": "trophy"},
            config=Config(home=".", enable_network=False),
        )
        self.assertEqual(feed.lots, [])
        self.assertTrue(any("network access is disabled" in gap for gap in feed.coverage_gaps))

    def test_mocked_live_preserves_nominal_usd_and_hidden_results(self):
        payload = {
            "nbHits": 3,
            "hits": [
                {
                    "objectID": "lot-trophy",
                    "title": "Buste de femme",
                    "creatorsDisplayTitle": "Pablo Picasso",
                    "creators": ["Pablo Picasso"],
                    "objectTypes": ["Painting", "All"],
                    "departments": ["Impressionist & Modern Art"],
                    "auctionName": "Masterpieces from the Lewis Collection",
                    "auctionLocation": "London",
                    "auctionDate": "2026-06-24T17:00Z",
                    "auctionType": "Live",
                    "auctionState": "LIVE",
                    "lotState": "Closed",
                    "lotDisplayNumber": "3",
                    "currency": "GBP",
                    "lowEstimate": 12_000_000,
                    "highEstimate": 18_000_000,
                    "slug": "/en/buy/auction/2026/lewis/buste-de-femme",
                    "isTestLot": False,
                    "withdrawn": False,
                    "isHidden": False,
                    "estimateUponRequest": False,
                },
                {
                    "objectID": "lot-test",
                    "title": "QA Test Lot",
                    "isTestLot": True,
                    "currency": "USD",
                    "lowEstimate": 20_000_000,
                    "highEstimate": 30_000_000,
                },
                {
                    "objectID": "lot-eur",
                    "title": "Visible Sale",
                    "creatorsDisplayTitle": "Claude Monet",
                    "objectTypes": ["Painting"],
                    "currency": "USD",
                    "lowEstimate": 10_000_000,
                    "highEstimate": 15_000_000,
                    "lotState": "Closed",
                    "slug": "/en/buy/auction/2026/ny/monet",
                },
            ],
        }
        gql = {
            "lot-trophy": {"bidState": {"sold": {"__typename": "ResultHidden"}}},
            "lot-eur": {
                "bidState": {
                    "sold": {
                        "__typename": "ResultVisible",
                        "finalPrice": {"amount": "14200000", "currency": "USD"},
                    }
                }
            },
        }
        with (
            patch("artscope.high_end._algolia_key", return_value="fake-key"),
            patch("artscope.high_end._usd_rates", return_value=({"USD": 1.0, "GBP": 0.8}, "2026-12-24", "https://api.frankfurter.app")),
            patch("artscope.high_end._fetch", return_value=json.dumps(payload)),
            patch("artscope.high_end._graphql_results", return_value=gql),
            patch("artscope.high_end._authority", return_value={"exact": "yes", "art_role": "yes", "description": "Master", "url": "https://www.wikidata.org/wiki/Q1"}),
        ):
            feed = load_high_end_auctions(
                {"tier": "trophy", "limit": 10},
                config=Config(home=".", enable_network=True),
            )
        self.assertEqual(len(feed.lots), 2)
        first = feed.lots[0]
        self.assertEqual(first.id, "lot-trophy")
        self.assertEqual(first.currency, "GBP")
        self.assertEqual(first.estimate_high_nominal, 18_000_000)
        self.assertEqual(first.estimate_high_usd, 22_500_000.0)
        self.assertEqual(first.tier_label, "Trophy ($10M+)")
        self.assertEqual(first.result_status, "ResultHidden")
        self.assertIsNone(first.realized_price_usd)

        second = feed.lots[1]
        self.assertEqual(second.result_status, "ResultVisible")
        self.assertEqual(second.realized_price_usd, 14_200_000.0)
        self.assertTrue(any("1 test, hidden, or withdrawn" in g for g in feed.coverage_gaps))

        ledger_item = first.to_ledger_item()
        self.assertEqual(ledger_item["benchmark"]["hidden_result_count"], 1)


if __name__ == "__main__":
    unittest.main()
