"""Tests for the ML-only router."""

import unittest
from dataclasses import replace

from app.evaluation.payments import generate_payments
from app.ml.predictor import build_predictor
from app.routing.ml_router import MLRouter
from app.routing.payment import Payment
from app.routing.static_router import StaticRuleRouter
from config.gateway_config import GATEWAY_SPECS, make_gateway


class StubPredictor:
    """Returns fixed probabilities, best first."""

    def __init__(self, probabilities):
        self.probabilities = probabilities

    def rank(self, payment, gateways):
        pairs = [
            (gateway.gateway_id, self.probabilities.get(gateway.gateway_id, 0.0))
            for gateway in gateways
        ]
        return sorted(pairs, key=lambda pair: pair[1], reverse=True)


class MLRouterTests(unittest.TestCase):
    """The router picks the best eligible gateway and never learns."""

    def setUp(self):
        self.gateways = [make_gateway(spec) for spec in GATEWAY_SPECS]

    def test_picks_highest_probability(self):
        predictor = StubPredictor(
            {"GW_A": 0.5, "GW_B": 0.9, "GW_C": 0.1, "GW_D": 0.2, "GW_E": 0.3}
        )
        router = MLRouter(self.gateways, predictor)
        self.assertEqual(router.choose(Payment("p", "UPI", 500)), "GW_B")

    def test_ties_break_by_gateway_order(self):
        predictor = StubPredictor({gateway.gateway_id: 0.5 for gateway in self.gateways})
        router = MLRouter(self.gateways, predictor)
        self.assertEqual(router.choose(Payment("p", "UPI", 500)), "GW_A")

    def test_only_considers_eligible_gateways(self):
        # GW_A has the top score but cannot handle Cards at 150000.
        predictor = StubPredictor(
            {"GW_A": 1.0, "GW_B": 0.2, "GW_C": 0.9, "GW_D": 0.1, "GW_E": 0.5}
        )
        router = MLRouter(self.gateways, predictor)
        self.assertEqual(router.choose(Payment("p", "Cards", 150000)), "GW_C")

    def test_returns_none_when_nothing_is_eligible(self):
        predictor = StubPredictor({})
        router = MLRouter(self.gateways, predictor)
        self.assertIsNone(router.choose(Payment("p", "Net Banking", 5)))
        self.assertEqual(router.last_scores, {})

    def test_last_scores_are_filled(self):
        predictor = StubPredictor(
            {"GW_A": 0.5, "GW_B": 0.9, "GW_C": 0.1, "GW_D": 0.2, "GW_E": 0.3}
        )
        router = MLRouter(self.gateways, predictor)
        router.choose(Payment("p", "UPI", 500))
        self.assertEqual(
            router.last_scores,
            {"GW_B": 0.9, "GW_A": 0.5, "GW_E": 0.3, "GW_D": 0.2},
        )

    def test_record_result_does_not_change_behaviour(self):
        predictor = StubPredictor(
            {"GW_A": 0.5, "GW_B": 0.9, "GW_C": 0.1, "GW_D": 0.2, "GW_E": 0.3}
        )
        router = MLRouter(self.gateways, predictor)
        payment = Payment("p", "UPI", 500)

        before = router.choose(payment)
        router.record_result({"gateway_id": before, "status": "FAILED"})
        self.assertEqual(router.choose(payment), before)


class MLRouterWithRealPredictorTests(unittest.TestCase):
    """The real predictor only ever produces eligible choices."""

    @classmethod
    def setUpClass(cls):
        cls.gateways = [make_gateway(spec) for spec in GATEWAY_SPECS]
        cls.router = MLRouter(cls.gateways, build_predictor(training_count=4000))

    def test_only_eligible_gateways_are_returned(self):
        gateways_by_id = {gateway.gateway_id: gateway for gateway in self.gateways}
        payments = [
            replace(payment, hour=index % 24)
            for index, payment in enumerate(
                generate_payments(200, seed=42, with_banks=True)
            )
        ]

        for payment in payments:
            chosen = self.router.choose(payment)
            if chosen is None:
                continue
            self.assertTrue(
                gateways_by_id[chosen].supports_transaction(
                    payment.payment_method, payment.amount
                )
            )

    def test_hdfc_upi_evening_picks_gw_a_less_than_static(self):
        payments = [
            Payment(f"h{i}", "UPI", 500, bank="HDFC", hour=20) for i in range(100)
        ]

        ml_count = sum(self.router.choose(payment) == "GW_A" for payment in payments)
        static_router = StaticRuleRouter(self.gateways)
        static_count = sum(
            static_router.choose(payment) == "GW_A" for payment in payments
        )

        self.assertLess(ml_count, static_count)


if __name__ == "__main__":
    unittest.main()
