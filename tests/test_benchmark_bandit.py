"""Tests for the multi-seed bandit benchmark command."""

import contextlib
import io
import re
import unittest

from app.benchmark_bandit import (
    EVALUATION_SEEDS,
    main,
    training_seed_for,
)

TEST_SEEDS = (42, 43)
TEST_TRAINING_COUNT = 1500
TEST_PAYMENT_COUNT = 200
ROUTERS = (
    "random",
    "round_robin",
    "static_rules",
    "ml_only",
    "bandit_only",
    "ml_bandit",
)


def run_main():
    """Run the benchmark with small deterministic inputs and capture output."""
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        main(
            seeds=TEST_SEEDS,
            training_count=TEST_TRAINING_COUNT,
            payment_count=TEST_PAYMENT_COUNT,
        )
    return output.getvalue()


class BenchmarkBanditTests(unittest.TestCase):
    """The benchmark covers both scenarios, all routers and is reproducible."""

    @classmethod
    def setUpClass(cls):
        cls.first_output = run_main()
        cls.second_output = run_main()

    def test_output_has_all_routers_in_both_scenarios(self):
        parts = self.first_output.split("Scenario: ")
        self.assertEqual(len(parts), 3)
        self.assertTrue(parts[1].startswith("stable"))
        self.assertTrue(parts[2].startswith("disruption"))
        for part in parts[1:]:
            for router in ROUTERS:
                self.assertIn(router, part)

    def test_second_run_gives_identical_output(self):
        self.assertEqual(self.first_output, self.second_output)

    def test_first_500_slice_handles_runs_under_500_payments(self):
        self.assertIn(f"{TEST_PAYMENT_COUNT} payments per run", self.first_output)
        self.assertIn("first 500 success", self.first_output)
        self.assertIn("first 500 controllable", self.first_output)

        # With only 200 payments the early slice is the whole run, so the
        # first-500 cells must equal the full-run cells.
        random_lines = [
            line
            for line in self.first_output.splitlines()
            if line.startswith("random") and "% +/-" in line
        ]
        self.assertEqual(len(random_lines), 2)
        for line in random_lines:
            cells = re.findall(r"\d+\.\d+% \+/- \d+\.\d+%", line)
            self.assertEqual(len(cells), 4)
            self.assertEqual(cells[0], cells[2])
            self.assertEqual(cells[1], cells[3])

    def test_training_seeds_do_not_overlap_evaluation_seeds(self):
        self.assertEqual(EVALUATION_SEEDS, tuple(range(42, 52)))
        training_seeds = {
            training_seed_for(seed) for seed in EVALUATION_SEEDS
        }
        self.assertEqual(len(training_seeds), len(EVALUATION_SEEDS))
        self.assertTrue(training_seeds.isdisjoint(EVALUATION_SEEDS))


if __name__ == "__main__":
    unittest.main()
