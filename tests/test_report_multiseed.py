"""Tests for the multi-seed benchmark report formatters."""

import unittest

from app.evaluation.report import (
    format_mean_gateway_share,
    format_multiseed_table,
    format_paired_differences,
)


class MultiseedTableTests(unittest.TestCase):
    """The multiseed table shows means and standard deviations per router."""

    def test_prints_one_row_per_router_with_percentages(self):
        summary = {
            "ml_only": {
                "full_success": (0.80, 0.02),
                "full_controllable": (0.82, 0.01),
                "early_success": (0.75, 0.04),
                "early_controllable": (0.78, 0.03),
            },
            "ml_bandit": {
                "full_success": (0.85, 0.015),
                "full_controllable": (0.88, 0.02),
                "early_success": (0.79, 0.025),
                "early_controllable": (0.81, 0.035),
            },
        }
        lines = format_multiseed_table(summary).splitlines()

        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[0].startswith("router"))
        self.assertIn("first 500 controllable", lines[0])
        self.assertTrue(lines[1].startswith("ml_only"))
        self.assertTrue(lines[2].startswith("ml_bandit"))
        self.assertIn("80.00% +/- 2.00%", lines[1])
        self.assertIn("78.00% +/- 3.00%", lines[1])
        self.assertIn("85.00% +/- 1.50%", lines[2])
        self.assertIn("81.00% +/- 3.50%", lines[2])

    def test_missing_or_none_values_show_n_a(self):
        summary = {
            "random": {
                "full_success": (None, None),
                "full_controllable": None,
            }
        }
        lines = format_multiseed_table(summary).splitlines()

        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[1].count("n/a"), 4)


class MeanGatewayShareTests(unittest.TestCase):
    """Mean gateway shares are printed as percentages per router."""

    def test_prints_gateway_columns_and_mean_percentages(self):
        shares = {
            "random": {"GW_A": 0.40, "GW_B": 0.60},
            "static_rules": {"GW_A": 0.50, "GW_B": 0.50},
        }
        lines = format_mean_gateway_share(shares).splitlines()

        self.assertEqual(len(lines), 3)
        self.assertIn("GW_A", lines[0])
        self.assertIn("GW_B", lines[0])
        self.assertTrue(lines[1].startswith("random"))
        self.assertIn("40.0%", lines[1])
        self.assertIn("60.0%", lines[1])
        self.assertTrue(lines[2].startswith("static_rules"))
        self.assertIn("50.0%", lines[2])

    def test_missing_gateway_shows_n_a(self):
        shares = {"random": {"GW_A": 0.40}, "ml_only": {"GW_B": 0.25}}
        lines = format_mean_gateway_share(shares).splitlines()

        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[1].count("n/a"), 1)


class PairedDifferencesTests(unittest.TestCase):
    """Paired differences show signed percentage points and win counts."""

    def test_prints_signed_differences_and_wins(self):
        rows = [
            {
                "label": "ml_bandit - ml_only",
                "window": "full run",
                "controllable_difference": 0.0123,
                "controllable_wins": 7,
                "success_difference": -0.005,
                "success_wins": 4,
                "seeds": 10,
            }
        ]
        lines = format_paired_differences(rows).splitlines()

        self.assertEqual(len(lines), 2)
        self.assertIn("ml_bandit - ml_only", lines[1])
        self.assertIn("full run", lines[1])
        self.assertIn("+1.23%", lines[1])
        self.assertIn("-0.50%", lines[1])
        self.assertIn("7/10", lines[1])
        self.assertIn("4/10", lines[1])

    def test_empty_rows_and_none_differences_are_safe(self):
        lines = format_paired_differences([]).splitlines()
        self.assertEqual(len(lines), 1)

        lines = format_paired_differences(
            [
                {
                    "label": "ml_bandit - bandit_only",
                    "window": "first 500",
                    "controllable_difference": None,
                    "controllable_wins": 0,
                    "success_difference": None,
                    "success_wins": 0,
                    "seeds": 2,
                }
            ]
        ).splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("n/a", lines[1])
        self.assertIn("0/2", lines[1])


if __name__ == "__main__":
    unittest.main()
