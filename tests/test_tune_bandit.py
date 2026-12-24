"""Tests for tuning the Thompson Sampling hyperparameters."""

import contextlib
import io
import unittest

from app.benchmark_bandit import EVALUATION_SEEDS, training_seed_for
from app.tune_bandit import (
    DISCOUNTS,
    PRIOR_STRENGTHS,
    VALIDATION_SEEDS,
    main,
)


class TuneBanditTests(unittest.TestCase):
    """Validation seeds stay separate and the grid runs end to end."""

    def test_validation_seeds_do_not_overlap_evaluation_seeds(self):
        self.assertEqual(VALIDATION_SEEDS, tuple(range(1000, 1005)))
        self.assertEqual(PRIOR_STRENGTHS, (10, 20, 50))
        self.assertEqual(DISCOUNTS, (0.99, 0.995, 0.999))

        evaluation_seeds = set(EVALUATION_SEEDS)
        training_seeds = {
            training_seed_for(seed) for seed in EVALUATION_SEEDS
        }
        self.assertTrue(
            set(VALIDATION_SEEDS).isdisjoint(
                evaluation_seeds | training_seeds
            )
        )

    def test_grid_runs_end_to_end_on_one_seed_and_100_payments(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            rows = main(
                seeds=(VALIDATION_SEEDS[0],),
                training_count=1500,
                payment_count=100,
            )

        self.assertEqual(len(rows), 9)
        self.assertEqual(
            {
                (row["prior_strength"], row["discount"])
                for row in rows
            },
            {
                (prior_strength, discount)
                for prior_strength in PRIOR_STRENGTHS
                for discount in DISCOUNTS
            },
        )
        averages = [row["average_full"] for row in rows]
        self.assertTrue(all(value is not None for value in averages))
        self.assertEqual(averages, sorted(averages, reverse=True))
        for row in rows:
            self.assertIsNotNone(row["stable_full"])
            self.assertIsNotNone(row["disruption_full"])
            self.assertIsNotNone(row["stable_first_500"])
            self.assertIsNotNone(row["disruption_first_500"])
        self.assertIn("Validation seeds: 1000", output.getvalue())
        self.assertIn("average full", output.getvalue())


if __name__ == "__main__":
    unittest.main()
