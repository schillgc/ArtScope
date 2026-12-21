from __future__ import annotations

from artscope.config import Config
from artscope.live_listings import (
    LiveListing,
    LiveListingFeed,
    _roi_signal,
    _score_listing,
    load_buy_now,
)


def test_offline_live_feed_records_gap_without_network(tmp_path):
    config = Config(home=tmp_path, enable_network=False)

    feed = load_buy_now({"limit": 5}, config=config)

    assert feed.listings == []
    assert any("network access is disabled" in gap for gap in feed.coverage_gaps)
    assert any(
        "No asking prices or ROI signals are shown" in gap for gap in feed.coverage_gaps
    )
    assert all(source["status"] == "network_disabled" for source in feed.sources)


def test_score_breakdown_is_transparent_and_bounded():
    score, parts, signal, confidence, gaps = _score_listing(
        price=6500,
        description=("Signed screenprint. Edition, paper, canvas, medium. " * 12),
        authority={"exact": "yes", "art_role": "yes", "description": "American artist", "url": "https://example.com/q"},
        source_url="https://example.com/lot",
        image_url="https://example.com/image.jpg",
        available_quantity=1,
    )

    assert 0 <= score <= 100
    assert round(sum(parts.values()), 1) == score
    assert parts["Authority (0-35)"] <= 35
    assert parts["Catalogue detail (0-25)"] <= 25
    assert parts["Price accessibility (0-25)"] <= 25
    assert parts["Listing transparency (0-15)"] <= 15
    assert signal in {"opportunity", "watch", "educational_only"}
    assert confidence in {"low", "medium", "high"}
    assert any("condition report" in gap.casefold() for gap in gaps)


def test_roi_signal_uses_live_comparable_basis_and_thin_evidence_caveat():
    benchmark = {
        "benchmark_usd": 14080.0,
        "benchmark_kind": "visible realized prices with buyer's premium",
        "lot_count": 1,
        "estimate_count": 0,
        "gaps": ["1 comparable lot(s)"],
    }

    roi = _roi_signal(
        ask=6700,
        benchmark=benchmark,
        value_score=90,
        source_url="https://example.com/lot",
        retrieved="2026-12-20T00:00:00Z",
        available_quantity=1,
    )

    assert roi["gap_pct"] == 110.1
    assert roi["evidence_points"] == 30
    assert roi["score"] <= 100
    assert "thin" in roi["label"]
    assert any("thin" in caveat for caveat in roi["caveats"])


def test_feed_round_trip_preserves_purchase_and_audit_fields():
    payload = {
        "generated_at": "2026-12-20T00:00:00Z",
        "retrieved_at": "2026-12-20T00:00:00Z",
        "source_label": "live public sources",
        "source_url": "https://example.com",
        "total_available": 7,
        "sources": [
            {
                "name": "Sotheby's Buy Now search index",
                "role": "published ask",
                "url": "https://example.com",
                "status": "public_access",
                "retrieved_at": "2026-12-20T00:00:00Z",
            }
        ],
        "listings": [
            {
                "id": "abc",
                "artist": "Example Artist",
                "title": "Example Work",
                "art_type": "Print",
                "department": "Prints",
                "asking_price_usd": 5000,
                "currency": "USD",
                "source_url": "https://example.com/lot",
                "image_url": "https://example.com/image.jpg",
                "available_quantity": 1,
                "published_at": "2026-12-01T00:00:00Z",
                "retrieved_at": "2026-12-20T00:00:00Z",
                "description": "Signed screenprint.",
                "value_score": 80,
                "signal_type": "opportunity",
                "confidence": "medium",
                "why": "Exact authority match and detailed catalogue.",
                "where_to_purchase": "Sotheby's Buy Now — https://example.com/lot",
                "when_to_purchase": "Available now; confirm on seller page.",
                "how_to_purchase": ["Open seller listing", "Use seller checkout"],
                "roi_signal": {"score": 88, "gap_pct": 20.0, "label": "live value candidate (thin comparables)"},
                "benchmark": {"benchmark_usd": 6000, "benchmark_kind": "visible realized prices"},
            }
        ],
        "coverage_gaps": ["condition unrecorded"],
    }

    feed = LiveListingFeed.from_dict(payload)
    result = feed.to_dict()

    assert result["listings"][0]["why"].startswith("Exact authority")
    assert result["listings"][0]["where_to_purchase"].startswith("Sotheby's")
    assert result["listings"][0]["roi_signal"]["score"] == 88
    assert result["sources"][0]["name"] == "Sotheby's Buy Now search index"
    assert feed.coverage_gaps == ["condition unrecorded"]
    assert isinstance(feed.listings[0], LiveListing)
