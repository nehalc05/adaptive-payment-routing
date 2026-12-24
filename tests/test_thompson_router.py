"""Tests for the Thompson Sampling routers."""

import unittest

from app.evaluation.evaluator import run_evaluation
from app.routing.payment import Payment
from app.routing.thompson_router import ThompsonRouter
from config.context_config import GATEWAY_IDS
from config.gateway_config import GATEWAY_SPECS, make_gateway


class StubPredictor:
    """Returns fixed probabilities without training a real model."""

    def __init__(self, probabilities):
        self.probabilities = probabilities
        self.calls = []

    def predict(self, payment, gateway_id):
        self.calls.append((payment.payment_id, gateway_id))
        return self.probabilities.get(gateway_id, 0.0)


class RaisingPredictor:
    """Fails immediately if a router ever tries to use it."""

    def predict(self, payment, gateway_id):
        raise AssertionError("predictor should not be called")


class MutablePredictor:
    """Returns one settable value, used to prove the stored expectation wins."""

    def __init__(self, value):
        self.value = value

    def predict(self, payment, gateway_id):
        return self.value


class ThompsonRouterConstructionTests(unittest.TestCase):
    """Modes, names and predictor requirements are enforced."""

    def setUp(self):
        self.gateways = [make_gateway(spec) for spec in GATEWAY_SPECS]

    def test_names_match_modes(self):
        ml_router = ThompsonRouter(
            self.gateways,
            "ml_bandit",
            seed=42,
            predictor=StubPredictor({}),
        )
        bandit_router = ThompsonRouter(self.gateways, "bandit_only", seed=42)

        self.assertEqual(ml_router.name, "ml_bandit")
        self.assertEqual(bandit_router.name, "bandit_only")

    def test_invalid_mode_raises_value_error(self):
        with self.assertRaises(ValueError):
            ThompsonRouter(
                self.gateways,
                "unknown_mode",
                seed=42,
                predictor=StubPredictor({}),
            )

    def test_ml_bandit_requires_a_predictor(self):
        with self.assertRaises(ValueError):
            ThompsonRouter(self.gateways, "ml_bandit", seed=42)

    def test_bandit_only_rejects_a_predictor(self):
        with self.assertRaises(ValueError):
            ThompsonRouter(
                self.gateways,
                "bandit_only",
                seed=42,
                predictor=StubPredictor({}),
            )


class ThompsonRouterChoiceTests(unittest.TestCase):
    """Only eligible gateways are scored, and choices are seeded."""

    def setUp(self):
        self.gateways = [make_gateway(spec) for spec in GATEWAY_SPECS]

    def payment(self, payment_id="p1", method="UPI", amount=500):
        return Payment(payment_id, method, amount, bank="HDFC", hour=12)

    def test_only_eligible_gateways_are_scored_and_chosen(self):
        probs = {
            "GW_A": 0.99,
            "GW_B": 0.10,
            "GW_C": 0.20,
            "GW_D": 0.98,
            "GW_E": 0.30,
        }
        predictor = StubPredictor(probs)
        router = ThompsonRouter(
            self.gateways, "ml_bandit", seed=42, predictor=predictor
        )
        # Cards at 150000 is eligible only on GW_B, GW_C and GW_E.
        chosen = router.choose(self.payment(method="Cards", amount=150000))

        eligible = {"GW_B", "GW_C", "GW_E"}
        self.assertIn(chosen, eligible)
        self.assertEqual(set(router.last_scores), eligible)
        self.assertEqual(set(router.last_means), eligible)
        self.assertEqual(set(router.last_expected), eligible)
        self.assertEqual({gateway_id for _, gateway_id in predictor.calls}, eligible)

    def test_unroutable_payment_returns_none_without_scoring(self):
        predictor = StubPredictor({})
        router = ThompsonRouter(
            self.gateways, "ml_bandit", seed=42, predictor=predictor
        )

        payment = self.payment(method="Net Banking", amount=5)
        self.assertIsNone(router.choose(payment))
        self.assertEqual(predictor.calls, [])
        self.assertEqual(router.last_scores, {})
        self.assertNotIn(payment.payment_id, router._routed)

    def test_bandit_only_never_touches_a_predictor(self):
        router = ThompsonRouter(self.gateways, "bandit_only", seed=42)
        self.assertIsNone(router.predictor)
        # Even if a predictor were attached later, bandit_only must ignore it.
        router.predictor = RaisingPredictor()

        payment = self.payment()
        chosen = router.choose(payment)
        self.assertIn(chosen, {"GW_A", "GW_B", "GW_D", "GW_E"})
        self.assertEqual(
            router.last_expected,
            {gateway_id: 0.5 for gateway_id in router.last_expected},
        )
        router.record_result(
            {
                "payment_id": payment.payment_id,
                "gateway_id": chosen,
                "status": "SUCCESS",
                "failure_category": None,
            }
        )
        self.assertNotEqual(router.bandit.evidence(chosen), (0.0, 0.0, 0.0))

    def test_same_seed_gives_same_choice_sequence(self):
        payments = [self.payment(f"p{i}") for i in range(30)]
        probs = {
            "GW_A": 0.80,
            "GW_B": 0.70,
            "GW_C": 0.60,
            "GW_D": 0.50,
            "GW_E": 0.40,
        }
        first = ThompsonRouter(
            self.gateways, "ml_bandit", seed=123, predictor=StubPredictor(probs)
        )
        second = ThompsonRouter(
            self.gateways, "ml_bandit", seed=123, predictor=StubPredictor(probs)
        )

        first_choices = [first.choose(payment) for payment in payments]
        second_choices = [second.choose(payment) for payment in payments]
        self.assertEqual(first_choices, second_choices)

    def test_different_seeds_can_give_different_choices(self):
        payments = [self.payment(f"p{i}") for i in range(30)]
        probs = {
            "GW_A": 0.80,
            "GW_B": 0.70,
            "GW_C": 0.60,
            "GW_D": 0.50,
            "GW_E": 0.40,
        }
        first = ThompsonRouter(
            self.gateways, "ml_bandit", seed=123, predictor=StubPredictor(probs)
        )
        other = ThompsonRouter(
            self.gateways, "ml_bandit", seed=124, predictor=StubPredictor(probs)
        )

        first_choices = [first.choose(payment) for payment in payments]
        other_choices = [other.choose(payment) for payment in payments]
        self.assertNotEqual(first_choices, other_choices)

    def test_last_scores_means_and_expected_are_filled(self):
        probs = {
            "GW_A": 0.95,
            "GW_B": 0.85,
            "GW_C": 0.75,
            "GW_D": 0.65,
            "GW_E": 0.55,
        }
        router = ThompsonRouter(
            self.gateways,
            "ml_bandit",
            seed=42,
            predictor=StubPredictor(probs),
            prior_strength=20,
        )
        chosen = router.choose(self.payment())

        # UPI at 500 is eligible on GW_A, GW_B, GW_D and GW_E.
        eligible = {"GW_A", "GW_B", "GW_D", "GW_E"}
        self.assertEqual(set(router.last_expected), eligible)
        self.assertEqual(set(router.last_means), eligible)
        self.assertEqual(set(router.last_scores), eligible)
        for gateway_id in eligible:
            self.assertAlmostEqual(router.last_expected[gateway_id], probs[gateway_id])
            self.assertAlmostEqual(router.last_means[gateway_id], probs[gateway_id])
            self.assertGreaterEqual(router.last_scores[gateway_id], 0.0)
            self.assertLessEqual(router.last_scores[gateway_id], 1.0)
        self.assertEqual(
            router.last_scores[chosen], max(router.last_scores.values())
        )

    def test_highest_probability_gateway_is_chosen_most_of_the_time(self):
        probs = {
            "GW_A": 0.95,
            "GW_B": 0.60,
            "GW_C": 0.20,
            "GW_D": 0.30,
            "GW_E": 0.40,
        }
        router = ThompsonRouter(
            self.gateways,
            "ml_bandit",
            seed=42,
            predictor=StubPredictor(probs),
            prior_strength=20,
        )
        payments = [self.payment(f"p{i}") for i in range(500)]
        wins = sum(router.choose(payment) == "GW_A" for payment in payments)

        self.assertGreater(wins, 400)
        for gateway_id in GATEWAY_IDS:
            self.assertEqual(
                router.bandit.evidence(gateway_id), (0.0, 0.0, 0.0)
            )


class ThompsonRouterLearningTests(unittest.TestCase):
    """Only final successes and gateway failures update the chosen gateway."""

    def setUp(self):
        self.gateways = [make_gateway(spec) for spec in GATEWAY_SPECS]
        self.probs = {
            "GW_A": 0.95,
            "GW_B": 0.85,
            "GW_C": 0.75,
            "GW_D": 0.65,
            "GW_E": 0.55,
        }

    def payment(self, payment_id="p1"):
        return Payment(payment_id, "UPI", 500, bank="HDFC", hour=12)

    def router(self, seed=42, predictor=None, discount=1.0):
        predictor = predictor or StubPredictor(self.probs)
        return ThompsonRouter(
            self.gateways,
            "ml_bandit",
            seed=seed,
            predictor=predictor,
            discount=discount,
        )

    def snapshot(self, router):
        return {
            gateway_id: router.bandit.evidence(gateway_id)
            for gateway_id in GATEWAY_IDS
        }

    def test_success_updates_only_chosen_gateway_with_stored_expected(self):
        predictor = MutablePredictor(0.80)
        router = self.router(predictor=predictor)
        payment = self.payment()
        before = self.snapshot(router)

        chosen = router.choose(payment)
        predictor.value = 0.10  # Must not be used by record_result.
        router.record_result(
            {
                "payment_id": payment.payment_id,
                "gateway_id": chosen,
                "status": "SUCCESS",
                "failure_category": None,
            }
        )

        self.assertEqual(router.bandit.evidence(chosen), (1.0, 0.80, 1.0))
        for gateway_id in GATEWAY_IDS:
            if gateway_id != chosen:
                self.assertEqual(
                    router.bandit.evidence(gateway_id), before[gateway_id]
                )

    def test_gateway_failure_updates_only_chosen_gateway_as_zero(self):
        router = self.router()
        payment = self.payment()
        before = self.snapshot(router)

        chosen = router.choose(payment)
        expected = router.last_expected[chosen]
        router.record_result(
            {
                "payment_id": payment.payment_id,
                "gateway_id": chosen,
                "status": "FAILED",
                "failure_category": "GATEWAY",
                "failure_reason": "GATEWAY_ERROR",
            }
        )

        self.assertEqual(
            router.bandit.evidence(chosen), (0.0, expected, 1.0)
        )
        for gateway_id in GATEWAY_IDS:
            if gateway_id != chosen:
                self.assertEqual(
                    router.bandit.evidence(gateway_id), before[gateway_id]
                )

    def test_customer_failure_does_not_change_state(self):
        router = self.router()
        payment = self.payment()
        chosen = router.choose(payment)
        before = self.snapshot(router)

        router.record_result(
            {
                "payment_id": payment.payment_id,
                "gateway_id": chosen,
                "status": "FAILED",
                "failure_category": "CUSTOMER",
                "failure_reason": "INSUFFICIENT_FUNDS",
            }
        )

        self.assertEqual(self.snapshot(router), before)
        self.assertNotIn(payment.payment_id, router._routed)

    def test_unknown_payment_and_unroutable_payment_do_not_change_state(self):
        router = self.router()
        before = self.snapshot(router)

        router.record_result(
            {
                "payment_id": "no_such_payment",
                "gateway_id": "GW_A",
                "status": "SUCCESS",
                "failure_category": None,
            }
        )
        unroutable = Payment(
            "unroutable", "Net Banking", 5, bank="HDFC", hour=12
        )
        self.assertIsNone(router.choose(unroutable))
        router.record_result(
            {
                "payment_id": unroutable.payment_id,
                "gateway_id": "GW_A",
                "status": "SUCCESS",
                "failure_category": None,
            }
        )

        self.assertEqual(self.snapshot(router), before)

    def test_duplicate_record_result_does_not_update_twice(self):
        router = self.router()
        payment = self.payment()
        chosen = router.choose(payment)
        expected = router.last_expected[chosen]
        result = {
            "payment_id": payment.payment_id,
            "gateway_id": chosen,
            "status": "SUCCESS",
            "failure_category": None,
        }

        router.record_result(result)
        after_first = self.snapshot(router)
        router.record_result(result)

        self.assertEqual(self.snapshot(router), after_first)
        self.assertEqual(
            router.bandit.evidence(chosen), (1.0, expected, 1.0)
        )

    def test_pending_result_waits_for_final_outcome(self):
        router = self.router()
        payment = self.payment()
        chosen = router.choose(payment)
        expected = router.last_expected[chosen]
        before = self.snapshot(router)

        router.record_result(
            {
                "payment_id": payment.payment_id,
                "gateway_id": chosen,
                "status": "UNKNOWN",
                "failure_category": "UNKNOWN_OUTCOME",
                "failure_reason": "TIMEOUT",
            }
        )
        self.assertEqual(self.snapshot(router), before)
        self.assertIn(payment.payment_id, router._routed)

        router.record_result(
            {
                "payment_id": payment.payment_id,
                "gateway_id": chosen,
                "status": "SUCCESS",
                "failure_category": None,
            }
        )
        self.assertEqual(
            router.bandit.evidence(chosen), (1.0, expected, 1.0)
        )
        self.assertNotIn(payment.payment_id, router._routed)

    def test_evaluator_payment_ids_wire_learning_end_to_end(self):
        created = []

        def factory(gateways, router_seed):
            router = ThompsonRouter(gateways, "bandit_only", seed=router_seed)
            created.append(router)
            return router

        payments = [
            Payment(f"p{i}", "UPI", 500, bank="HDFC") for i in range(80)
        ]
        run_evaluation(
            factory,
            payments,
            seed=42,
            pending_probability=1.0,
        )

        router = created[0]
        self.assertTrue(
            any(
                router.bandit.evidence(gateway_id) != (0.0, 0.0, 0.0)
                for gateway_id in GATEWAY_IDS
            )
        )


if __name__ == "__main__":
    unittest.main()
