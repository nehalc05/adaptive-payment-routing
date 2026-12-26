"""Tests for tuning CUSUM drift and threshold on validation seeds."""

import contextlib
import io
import unittest

from app.benchmark_bandit import EVALUATION_SEEDS, training_seed_for
from app.tune_cusum import (
    DRIFTS,
    MAX_STABLE_LOSS,
    RESET_MODES,
    THRESHOLDS,
    VALIDATION_SEEDS,
    main,
    run_tuning,
)


class TuneCusumTests(unittest.TestCase):
    """Validation seeds stay separate and one small smoke run completes."""

    def test_validation_seeds_do_not_overlap_evaluation_seeds(self):
        self.assertEqual(VALIDATION_SEEDS, tuple(range(1000, 1005)))
        self.assertEqual(DRIFTS, (0.02, 0.05, 0.10))
        self.assertEqual(THRESHOLDS, (3, 4, 6))
        self.assertEqual(RESET_MODES, ("plain", "replay"))
        self.assertAlmostEqual(MAX_STABLE_LOSS, 0.0025)

        evaluation_seeds = set(EVALUATION_SEEDS)
        training_seeds = {
            training_seed_for(seed) for seed in EVALUATION_SEEDS
        }
        self.assertTrue(
            set(VALIDATION_SEEDS).isdisjoint(
                evaluation_seeds | training_seeds
            )
        )
        self.assertTrue(
            set(VALIDATION_SEEDS).isdisjoint(
                {training_seed_for(seed) for seed in VALIDATION_SEEDS}
            )
        )
        with self.assertRaises(ValueError):
            run_tuning(
                seeds=(EVALUATION_SEEDS[0],),
                training_count=1,
                payment_count=1,
            )

    def test_one_seed_smoke_run_completes_and_prints_report(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = main(
                seeds=(VALIDATION_SEEDS[0],),
                training_count=500,
                payment_count=50,
                workers=1,
            )

        rows = result["rows"]
        expected_keys = {
            (drift, threshold, reset_mode)
            for drift in DRIFTS
            for threshold in THRESHOLDS
            for reset_mode in RESET_MODES
        }
        self.assertEqual(len(rows), len(expected_keys))
        self.assertEqual(
            {
                (row["drift"], row["threshold"], row["reset_mode"])
                for row in rows
            },
            expected_keys,
        )

        baseline = result["baseline"]
        for key in (
            "stable_full",
            "stable_first_500",
            "disruption_full",
            "disruption_first_500",
        ):
            self.assertIsNotNone(baseline[key])

        for row in rows:
            self.assertEqual(row["seeds"], 1)
            for key in (
                "stable_full",
                "stable_first_500",
                "disruption_full",
                "disruption_first_500",
                "stable_full_diff",
                "stable_first_500_diff",
                "disruption_full_diff",
                "disruption_first_500_diff",
                "stable_down_alarms_per_run",
            ):
                self.assertIsNotNone(row[key])
            self.assertGreaterEqual(row["stable_down_alarms_per_run"], 0)
            self.assertLessEqual(
                row["disruption_missed"], row["disruption_events"]
            )
            self.assertGreater(row["disruption_events"], 0)
            if row["disruption_delay"] is not None:
                self.assertGreaterEqual(row["disruption_delay"], 0)

        selection = result["selection"]
        if selection is not None:
            self.assertGreaterEqual(
                selection["stable_full_diff"], -MAX_STABLE_LOSS
            )
        else:
            self.assertTrue(
                all(
                    row["stable_full_diff"] < -MAX_STABLE_LOSS
                    for row in rows
                )
            )

        text = output.getvalue()
        self.assertIn("Validation seeds: 1000", text)
        self.assertIn("No-CUSUM baseline:", text)
        self.assertIn("Grid results:", text)
        self.assertIn("Paired differences vs no-CUSUM baseline:", text)
        self.assertIn("Selection:", text)


if __name__ == "__main__":
    unittest.main()
