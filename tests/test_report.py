"""Tests for the benchmark text report and command."""

import contextlib
import io
import unittest

from app.benchmark_baselines import main
from app.evaluation.evaluator import compare_routers
from app.evaluation.payments import generate_payments
from app.evaluation.report import format_comparison, format_gateway_share
from app.evaluation.scenarios import stable_scenario
from app.routing.registry import BASELINE_ROUTERS


class ReportTests(unittest.TestCase):
    """The tables have one row per router and survive empty input."""

    def setUp(self):
        payments = generate_payments(100, seed=42)
        self.runs = compare_routers(
            BASELINE_ROUTERS, payments, seed=42, scenario=stable_scenario
        )

    def test_comparison_has_one_row_per_router(self):
        lines = format_comparison(self.runs).splitlines()
        self.assertEqual(len(lines), 1 + len(BASELINE_ROUTERS))
        for name in BASELINE_ROUTERS:
            self.assertTrue(any(line.startswith(name) for line in lines[1:]))

    def test_gateway_share_has_one_row_per_router(self):
        lines = format_gateway_share(self.runs).splitlines()
        self.assertEqual(len(lines), 1 + len(BASELINE_ROUTERS))

    def test_empty_input_does_not_crash(self):
        self.assertEqual(len(format_comparison({}).splitlines()), 1)
        self.assertEqual(len(format_gateway_share({}).splitlines()), 1)

    def test_main_output_is_reproducible_and_labelled(self):
        first = io.StringIO()
        second = io.StringIO()
        with contextlib.redirect_stdout(first):
            main()
        with contextlib.redirect_stdout(second):
            main()

        output = first.getvalue()
        self.assertEqual(output, second.getvalue())
        self.assertIn("Scenario: stable", output)
        self.assertIn("Scenario: disruption", output)


if __name__ == "__main__":
    unittest.main()
