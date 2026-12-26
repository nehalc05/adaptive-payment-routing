"""Tests for the final multi-seed CUSUM benchmark."""

import contextlib
import io
import unittest

from app import benchmark_bandit
from app.benchmark_cusum import (
    CUSUM_ROUTER,
    EVALUATION_SEEDS,
    PAIRED_SPECS,
    ROUTER_LABELS,
    SCENARIO_NAMES,
    main,
)
from app.benchmark_bandit import SUMMARY_METRICS
from app.tune_cusum import VALIDATION_SEEDS
from config.cusum_config import (
    CUSUM_DRIFT,
    CUSUM_RESET_MODE,
    CUSUM_THRESHOLD,
)

TEST_SEEDS = (42, 43)
TEST_TRAINING_COUNT = 1000
TEST_PAYMENT_COUNT = 100


def run_main():
    """Run the benchmark with small deterministic inputs and capture output."""
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        summary = main(
            seeds=TEST_SEEDS,
            training_count=TEST_TRAINING_COUNT,
            payment_count=TEST_PAYMENT_COUNT,
            workers=1,
        )
    return output.getvalue(), summary


class BenchmarkCusumTests(unittest.TestCase):
    """The CUSUM benchmark is complete, reproducible and matches bandit."""

    @classmethod
    def setUpClass(cls):
        cls.first_output, cls.first_summary = run_main()
        cls.second_output, cls.second_summary = run_main()
        cls.bandit_summary = benchmark_bandit.run_benchmark(
            seeds=TEST_SEEDS,
            training_count=TEST_TRAINING_COUNT,
            payment_count=TEST_PAYMENT_COUNT,
        )

    def test_evaluation_seeds_and_chosen_settings_are_fixed(self):
        self.assertEqual(EVALUATION_SEEDS, tuple(range(42, 52)))
        self.assertEqual(SCENARIO_NAMES, ("stable", "disruption"))
        self.assertEqual(
            ROUTER_LABELS,
            ("ml_only", "bandit_only", "ml_bandit", "ml_bandit_cusum"),
        )
        self.assertTrue(
            set(EVALUATION_SEEDS).isdisjoint(VALIDATION_SEEDS)
        )

        self.assertEqual(CUSUM_DRIFT, 0.05)
        self.assertEqual(CUSUM_THRESHOLD, 6.0)
        self.assertEqual(CUSUM_RESET_MODE, "replay")
        self.assertEqual(
            self.first_summary["settings"],
            {
                "drift": CUSUM_DRIFT,
                "threshold": CUSUM_THRESHOLD,
                "reset_mode": CUSUM_RESET_MODE,
            },
        )
        self.assertIn(
            "Chosen CUSUM settings: drift=0.05, threshold=6, "
            "reset_mode=replay",
            self.first_output,
        )

    def test_second_run_gives_identical_output(self):
        self.assertEqual(self.first_output, self.second_output)
        self.assertEqual(self.first_summary, self.second_summary)

    def test_output_covers_scenarios_routers_and_cusum_diagnostics(self):
        parts = self.first_output.split("Scenario: ")
        self.assertEqual(len(parts), 3)
        self.assertTrue(parts[1].startswith("stable"))
        self.assertTrue(parts[2].startswith("disruption"))
        for part in parts[1:]:
            for label in ROUTER_LABELS:
                self.assertIn(label, part)
            self.assertIn("full success", part)
            self.assertIn("full controllable", part)
            self.assertIn("first 500 success", part)
            self.assertIn("first 500 controllable", part)
            self.assertIn("Mean gateway share of routed payments:", part)
            self.assertIn("Paired comparisons:", part)
            self.assertIn("Context effects: enabled", part)
            self.assertIn(f"{CUSUM_ROUTER} - ml_only", part)
            self.assertIn(f"{CUSUM_ROUTER} - bandit_only", part)
            self.assertIn(f"{CUSUM_ROUTER} - ml_bandit", part)

        self.assertIn(
            'CUSUM false "down" alarms in stable:', parts[1]
        )
        self.assertIn("CUSUM detection in disruption:", parts[2])
        for label in (
            "GW_B outage",
            "GW_A degradation",
            "GW_E timeout outage",
        ):
            self.assertIn(label, parts[2])

    def test_summary_has_all_metrics_pairs_and_alarm_stats(self):
        for scenario_name in SCENARIO_NAMES:
            scenario = self.first_summary["scenarios"][scenario_name]
            self.assertEqual(
                set(scenario["routers"]), set(ROUTER_LABELS)
            )
            for label in ROUTER_LABELS:
                router = scenario["routers"][label]
                for key in SUMMARY_METRICS:
                    mean_value, std_value = router[key]
                    self.assertIsNotNone(mean_value)
                    self.assertIsNotNone(std_value)
                self.assertGreaterEqual(len(router["gateway_share"]), 1)

            paired = scenario["paired"]
            self.assertEqual(len(paired), len(PAIRED_SPECS))
            for row in paired:
                self.assertEqual(row["seeds"], len(TEST_SEEDS))
                self.assertTrue(
                    row["label"].startswith(f"{CUSUM_ROUTER} - ")
                )
                self.assertIn(row["window"], ("full run", "first 500"))
                self.assertIsNotNone(row["controllable_difference"])
                self.assertIsNotNone(row["success_difference"])
                self.assertLessEqual(
                    row["controllable_wins"], len(TEST_SEEDS)
                )
                self.assertLessEqual(row["success_wins"], len(TEST_SEEDS))

        stable = self.first_summary["scenarios"]["stable"]["cusum"]
        false_downs = stable["false_down_alarms"]
        self.assertEqual(len(false_downs["by_seed"]), len(TEST_SEEDS))
        self.assertEqual(
            false_downs["total"], sum(false_downs["by_seed"])
        )
        self.assertEqual(
            false_downs["total"],
            sum(false_downs["by_gateway"].values()),
        )

        disruption = self.first_summary["scenarios"]["disruption"][
            "cusum"
        ]
        self.assertEqual(len(disruption["events"]), 3)
        self.assertEqual(
            disruption["total_events"],
            len(TEST_SEEDS) * len(disruption["events"]),
        )
        self.assertEqual(
            disruption["detected"] + disruption["missed"],
            disruption["total_events"],
        )
        self.assertEqual(
            disruption["missed"],
            sum(event["missed"] for event in disruption["events"]),
        )
        for event in disruption["events"]:
            self.assertEqual(
                event["detected"] + event["missed"], len(TEST_SEEDS)
            )
            if event["detected"]:
                self.assertIsNotNone(event["mean_delay"])
                self.assertGreaterEqual(event["mean_delay"], 0)
            else:
                self.assertIsNone(event["mean_delay"])

    def test_ml_bandit_matches_app_benchmark_bandit_exactly(self):
        for scenario_name in SCENARIO_NAMES:
            ours = self.first_summary["scenarios"][scenario_name][
                "routers"
            ]["ml_bandit"]
            theirs = self.bandit_summary[scenario_name]["routers"][
                "ml_bandit"
            ]
            self.assertEqual(ours, theirs)


if __name__ == "__main__":
    unittest.main()
