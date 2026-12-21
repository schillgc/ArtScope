import unittest

from artscope.models import Lot
from artscope.normalize import cpi_adjust, median
from artscope.valuation.comparables import select_comparables
from artscope.valuation.hedonic import fit_hedonic, predict_hedonic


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


if __name__ == "__main__":
    unittest.main()
