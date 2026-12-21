"""Tests for training, model selection and calibration."""

import unittest

from app.ml.evaluate import reliability_table
from app.ml.features import build_matrix
from app.ml.train import train_predictor_bundle


class TrainTests(unittest.TestCase):
    """Training is reproducible and the chosen model beats the references."""

    @classmethod
    def setUpClass(cls):
        cls.bundle = train_predictor_bundle(training_count=4000)

    def test_same_seed_gives_identical_predictions(self):
        other = train_predictor_bundle(training_count=4000)
        rows = [
            {
                "payment_method": "UPI",
                "bank": "HDFC",
                "amount": 500,
                "hour": 20,
                "gateway_id": "GW_A",
                "label": 1,
            },
            {
                "payment_method": "Cards",
                "bank": "SBI",
                "amount": 150000,
                "hour": 8,
                "gateway_id": "GW_B",
                "label": 0,
            },
        ]
        matrix, _ = build_matrix(rows)

        self.assertEqual(
            list(self.bundle["model"].predict_proba(matrix)[:, 1]),
            list(other["model"].predict_proba(matrix)[:, 1]),
        )

    def test_chosen_model_is_a_candidate(self):
        self.assertIn(
            self.bundle["chosen_model_name"],
            ("logistic_regression", "hist_gradient_boosting"),
        )

    def test_chosen_model_beats_references_on_test(self):
        comparison = self.bundle["comparison"]
        chosen_log_loss = comparison[self.bundle["chosen_model_name"]]["test"][
            "log_loss"
        ]
        self.assertLess(
            chosen_log_loss,
            comparison["references"]["config_rate"]["test"]["log_loss"],
        )
        self.assertLess(
            chosen_log_loss,
            comparison["references"]["global_rate"]["test"]["log_loss"],
        )

    def test_reliability_counts_add_up(self):
        table = self.bundle["reliability"]
        self.assertEqual(
            sum(row["count"] for row in table["buckets"]), self.bundle["test_size"]
        )

    def test_brier_is_between_zero_and_one(self):
        brier = self.bundle["comparison"][self.bundle["chosen_model_name"]]["test"][
            "brier"
        ]
        self.assertGreaterEqual(brier, 0)
        self.assertLessEqual(brier, 1)

    def test_reliability_handles_empty_bucket(self):
        table = reliability_table([0.05], [1])
        counts = [row["count"] for row in table["buckets"]]

        self.assertEqual(counts[0], 1)
        self.assertEqual(sum(counts), 1)
        self.assertIsNone(table["buckets"][-1]["mean_probability"])

    def test_importances_are_not_empty(self):
        self.assertTrue(self.bundle["importances"])
        for item in self.bundle["importances"]:
            self.assertIn("feature", item)
            self.assertIn("importance", item)


if __name__ == "__main__":
    unittest.main()
