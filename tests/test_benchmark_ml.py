"""Tests for the ML benchmark command and its formatters."""

import contextlib
import io
import unittest

from app.benchmark_ml import main
from app.evaluation.report import format_model_comparison, format_reliability_table


class BenchmarkMLTests(unittest.TestCase):
    """The benchmark prints every section and is reproducible."""

    def test_output_contains_scenarios_routers_and_tables(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            main(training_count=3000, payment_count=600)
        text = output.getvalue()

        self.assertIn("Scenario: stable", text)
        self.assertIn("Scenario: disruption", text)
        self.assertIn("Context effects: enabled", text)
        for router in ("random", "round_robin", "static_rules", "ml_only"):
            self.assertIn(router, text)
        self.assertIn("First 500 payments:", text)
        # Both table headers appear (full run and early view).
        self.assertGreaterEqual(text.count("controllable"), 4)
        self.assertIn("expected calibration error", text)

    def test_two_runs_give_identical_output(self):
        first = io.StringIO()
        second = io.StringIO()
        with contextlib.redirect_stdout(first):
            main(training_count=3000, payment_count=600)
        with contextlib.redirect_stdout(second):
            main(training_count=3000, payment_count=600)
        self.assertEqual(first.getvalue(), second.getvalue())

    def test_formatters_handle_empty_input(self):
        self.assertIn("chosen model", format_model_comparison({}))
        self.assertIn("expected calibration error", format_reliability_table({}))


if __name__ == "__main__":
    unittest.main()
