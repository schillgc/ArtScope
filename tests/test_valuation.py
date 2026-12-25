import math
import unittest

from artscope.models import Lot
from artscope.normalize import cpi_adjust, median
from artscope.valuation.comparables import select_comparables
from artscope.valuation.hedonic import (
    fit_hedonic,
    predict_hedonic,
    predict_hedonic_interval,
)


def make_lot(i, artist, medium, size, hammer, year="2023-05-01"):
    return Lot(
        id=f"l{i}", house="H", artist=artist, title=f"t{i}",
        medium=medium, size_cm=size, hammer=hammer, sale_date=year,
        unique=True,
    )


class TestValuation(unittest.TestCase):
    def test_cpi_adjust_noop(self):
        self.assertAlmostEqual(cpi_adjust(1000, 2026, 2026), 1000, places=2)

    def test_cpi_adjust_increases(self):
        self.assertGreater(cpi_adjust(1000, 1990, 2026), 1000)

    def test_median(self):
        self.assertEqual(median([1, 2, 3, 4]), 2.5)
        self.assertEqual(median([]), None)

    def test_select_comparables_filters_artist(self):
        target = make_lot(0, "A", "oil on canvas", 100, None)
        pool = [
            make_lot(1, "A", "oil on canvas", 100, 1000),
            make_lot(2, "B", "oil on canvas", 100, 2000),
        ]
        comps = select_comparables(target, pool)
        self.assertEqual([c.id for c in comps], ["l1"])

    def test_hedonic_fit_and_predict(self):
        pool = [
            make_lot(1, "A", "oil on canvas", 100, 1_000_000),
            make_lot(2, "A", "oil on canvas", 200, 2_000_000),
            make_lot(3, "A", "watercolor on paper", 50, 100_000),
            make_lot(4, "A", "oil on canvas", 150, 1_500_000),
        ]
        model = fit_hedonic(pool, tiers={"A": 3}, exhibitions={"A": 20})
        self.assertIsNotNone(model)
        target = make_lot(9, "A", "oil on canvas", 100, None)
        pred = predict_hedonic(model, target, artist_tier=3, exhibition_count=20)
        self.assertGreater(pred, 0)

    def test_hedonic_interval_contains_prediction_and_reports_fit(self):
        pool = [
            make_lot(1, "A", "oil on canvas", 80, 800_000),
            make_lot(2, "A", "oil on canvas", 100, 1_000_000),
            make_lot(3, "A", "oil on canvas", 120, 1_200_000),
            make_lot(4, "A", "oil on canvas", 150, 1_500_000),
        ]
        model = fit_hedonic(pool, tiers={"A": 3})
        self.assertIsNotNone(model)
        assert model is not None
        target = make_lot(5, "A", "oil on canvas", 100, None)
        point = predict_hedonic(model, target, artist_tier=3)
        low, high = predict_hedonic_interval(model, target, artist_tier=3)
        self.assertLessEqual(low, point)
        self.assertGreaterEqual(high, point)
        self.assertEqual(model.n, 4)
        self.assertTrue(math.isfinite(model.r_squared))
        self.assertGreaterEqual(model.rmse, 0)
        self.assertEqual(model.band_calibration, "jackknife_plus")
        self.assertEqual(len(model.loo_abs_errors or []), model.n)
        self.assertIsNotNone(model.loo_rmse)
        self.assertIsNotNone(model.loo_bias)

    def test_small_hedonic_sample_labels_uncalibrated_fallback(self):
        model = fit_hedonic([
            make_lot(1, "A", "oil on canvas", 80, 800_000),
            make_lot(2, "A", "oil on canvas", 100, 1_000_000),
            make_lot(3, "A", "oil on canvas", 120, 1_200_000),
        ])
        self.assertIsNotNone(model)
        assert model is not None
        self.assertEqual(model.band_calibration, "rmse_fallback")
        self.assertIsNone(model.loo_rmse)


if __name__ == "__main__":
    unittest.main()
