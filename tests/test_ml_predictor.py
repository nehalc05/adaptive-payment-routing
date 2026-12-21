"""Tests for the SuccessPredictor interface."""

import unittest

from app.ml.predictor import SuccessPredictor, build_predictor
from app.routing.payment import Payment
from config.gateway_config import GATEWAY_SPECS, make_gateway


class StubModel:
    """Always predicts the same probability."""

    def predict_proba(self, matrix):
        return [[0.5, 0.5] for _ in matrix]


class PredictorTests(unittest.TestCase):
    """The predictor is bounded, deterministic, read-only and validated."""

    @classmethod
    def setUpClass(cls):
        cls.predictor = build_predictor(training_count=4000)
        cls.gateways = [make_gateway(spec) for spec in GATEWAY_SPECS]

    def _payment(self, bank="HDFC", hour=20):
        return Payment("p", "UPI", 500, bank=bank, hour=hour)

    def test_probabilities_in_range(self):
        for gateway in self.gateways:
            probability = self.predictor.predict(self._payment(), gateway.gateway_id)
            self.assertGreaterEqual(probability, 0.0)
            self.assertLessEqual(probability, 1.0)

    def test_rank_is_sorted_and_covers_given_gateways(self):
        given = self.gateways[:3]
        ranked = self.predictor.rank(self._payment(), given)

        self.assertEqual(
            {gateway_id for gateway_id, _ in ranked},
            {gateway.gateway_id for gateway in given},
        )
        probabilities = [probability for _, probability in ranked]
        self.assertEqual(probabilities, sorted(probabilities, reverse=True))

    def test_ties_keep_gateway_order(self):
        predictor = SuccessPredictor(StubModel(), [])
        ranked = predictor.rank(self._payment(), self.gateways)
        self.assertEqual(
            [gateway_id for gateway_id, _ in ranked],
            [gateway.gateway_id for gateway in self.gateways],
        )

    def test_missing_bank_or_hour_raises(self):
        with self.assertRaises(ValueError):
            self.predictor.predict(self._payment(bank=None), "GW_A")
        with self.assertRaises(ValueError):
            self.predictor.predict(self._payment(hour=None), "GW_A")

    def test_predicting_twice_gives_the_same_answer(self):
        payment = self._payment()
        first = self.predictor.predict(payment, "GW_A")
        second = self.predictor.predict(payment, "GW_A")
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
