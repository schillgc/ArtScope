from __future__ import annotations

import unittest

from artscope.valuation.costs import calculate_costs


class TestCostCalculator(unittest.TestCase):
    def test_all_in_acquisition_breakeven_and_net_roi(self):
        result = calculate_costs(
            100_000,
            buyers_premium_pct=20.0,
            tax_pct=10.0,
            shipping_and_insurance_usd=2_000,
            framing_and_conservation_usd=1_000,
            seller_commission_pct=10.0,
            resale_misc_cost_usd=500,
            holding_years=2.0,
            annual_holding_cost_usd=750,
            target_resale_usd=200_000,
        )
        # hammer 100k + 20% BP = 120k; + 10% tax = 132k; + 3k ship/cons = 135k
        self.assertEqual(result.buyers_premium_usd, 20_000.0)
        self.assertEqual(result.tax_usd, 12_000.0)
        self.assertEqual(result.total_acquisition_cost_usd, 135_000.0)
        # + 2 * 750 holding = 136,500
        self.assertEqual(result.total_economic_cost_usd, 136_500.0)
        # (136,500 + 500) / 0.9 = 152,222.22
        self.assertAlmostEqual(result.breakeven_resale_usd, 152_222.22, places=2)
        # net proceeds = 200k * 0.9 - 500 = 179,500; profit = 43,000
        self.assertEqual(result.net_resale_proceeds_usd, 179_500.0)
        self.assertEqual(result.net_profit_usd, 43_000.0)
        self.assertAlmostEqual(result.net_roi_pct or 0.0, 31.5, places=1)
        self.assertIsNotNone(result.annualized_roi_pct)

    def test_zero_fees_and_validation(self):
        simple = calculate_costs(10_000)
        self.assertEqual(simple.total_acquisition_cost_usd, 10_000.0)
        self.assertEqual(simple.breakeven_resale_usd, 10_000.0)
        self.assertIsNone(simple.net_roi_pct)
        with self.assertRaises(ValueError):
            calculate_costs(0)
        with self.assertRaises(ValueError):
            calculate_costs(1_000, buyers_premium_pct=-1)
        with self.assertRaises(ValueError):
            calculate_costs(1_000, seller_commission_pct=100)


if __name__ == "__main__":
    unittest.main()
