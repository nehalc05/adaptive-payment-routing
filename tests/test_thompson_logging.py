"""Tests for ThompsonRouter decision and outcome logging."""

import json
import unittest
from dataclasses import FrozenInstanceError

from app.evaluation.evaluator import run_evaluation
from app.routing.payment import Payment
from app.routing.thompson_router import ThompsonRouter
from config.context_config import GATEWAY_IDS
from config.gateway_config import GATEWAY_SPECS, make_gateway


class StubPredictor:
    """Returns fixed probabilities without training a real model."""

    def __init__(self, probabilities):
        self.probabilities = probabilities

    def predict(self, payment, gateway_id):
        return self.probabilities.get(gateway_id, 0.0)


PROBABILITIES = {
    "GW_A": 0.95,
    "GW_B": 0.85,
    "GW_C": 0.75,
    "GW_D": 0.65,
    "GW_E": 0.55,
}


def make_router(keep_log):
    """Build a fresh ML-bandit router with a stub predictor."""
    gateways = [make_gateway(spec) for spec in GATEWAY_SPECS]
    return ThompsonRouter(
        gateways,
        "ml_bandit",
        seed=42,
        predictor=StubPredictor(PROBABILITIES),
        keep_log=keep_log,
    )


def make_payment(index):
    return Payment(f"p{index:03d}", "UPI", 500, bank="HDFC", hour=12)


def route_sequence(router, payments):
    """Route payments and feed alternating success/gateway-failure results."""
    choices = []
    for index, payment in enumerate(payments):
        chosen = router.choose(payment)
        choices.append(chosen)
        if chosen is None:
            continue
        success = index % 2 == 0
        router.record_result(
            {
                "payment_id": payment.payment_id,
                "gateway_id": chosen,
                "status": "SUCCESS" if success else "FAILED",
                "failure_category": None if success else "GATEWAY",
                "failure_reason": None if success else "GATEWAY_ERROR",
            }
        )
    return choices


def evidence_snapshot(router):
    return {
        gateway_id: router.bandit.evidence(gateway_id)
        for gateway_id in GATEWAY_IDS
    }


class ThompsonLoggingTests(unittest.TestCase):
    """Logging is optional and never changes routing choices."""

    def test_keep_log_true_and_false_make_same_choices_and_state(self):
        payments = [make_payment(index) for index in range(20)]
        logged = make_router(keep_log=True)
        silent = make_router(keep_log=False)

        logged_choices = route_sequence(logged, payments)
        silent_choices = route_sequence(silent, payments)

        self.assertEqual(logged_choices, silent_choices)
        self.assertEqual(evidence_snapshot(logged), evidence_snapshot(silent))
        self.assertEqual(len(logged.decisions), 20)
        self.assertEqual(len(logged.outcomes), 20)
        self.assertEqual(silent.decisions, [])
        self.assertEqual(silent.outcomes, [])
        self.assertIsNotNone(silent.last_decision)

    def test_identical_runs_produce_equal_logs(self):
        payments = [make_payment(index) for index in range(12)]
        first = make_router(keep_log=True)
        second = make_router(keep_log=True)

        route_sequence(first, payments)
        route_sequence(second, payments)

        self.assertEqual(first.decisions, second.decisions)
        self.assertEqual(first.outcomes, second.outcomes)
        self.assertEqual(
            [trace.to_dict() for trace in first.decisions],
            [trace.to_dict() for trace in second.decisions],
        )
        self.assertEqual(
            [trace.to_dict() for trace in first.outcomes],
            [trace.to_dict() for trace in second.outcomes],
        )

    def test_to_dict_is_json_serialisable_and_rounds_floats(self):
        router = make_router(keep_log=True)
        payment = make_payment(0)
        chosen = router.choose(payment)
        decision = router.last_decision

        payload = decision.to_dict()
        self.assertEqual(json.loads(json.dumps(payload)), payload)
        self.assertIsInstance(payload["eligible"], list)
        for key in ("expected", "alphas", "betas", "means", "samples"):
            self.assertIsInstance(payload[key], dict)
            for value in payload[key].values():
                self.assertIsInstance(value, float)
                self.assertEqual(value, round(value, 6))

        router.record_result(
            {
                "payment_id": payment.payment_id,
                "gateway_id": chosen,
                "status": "SUCCESS",
                "failure_category": None,
            }
        )
        outcome_payload = router.outcomes[0].to_dict()
        self.assertEqual(
            json.loads(json.dumps(outcome_payload)), outcome_payload
        )

        with self.assertRaises(FrozenInstanceError):
            decision.chosen = "GW_A"
        with self.assertRaises(FrozenInstanceError):
            router.outcomes[0].used_for_update = False

    def test_reason_contains_chosen_gateway_and_real_values(self):
        router = make_router(keep_log=True)
        payment = make_payment(0)
        chosen = router.choose(payment)
        decision = router.last_decision

        expected = router.last_expected[chosen]
        mean = router.last_means[chosen]
        sample = router.last_scores[chosen]

        self.assertIn(chosen, decision.reason)
        self.assertTrue(decision.reason.startswith(f"{chosen} chosen:"))
        self.assertIn(f"ML {expected:.2f}", decision.reason)
        self.assertIn(f"live adj {mean - expected:+.2f}", decision.reason)
        self.assertIn(f"sample {sample:.2f}", decision.reason)
        self.assertNotIn("\n", decision.reason)

    def test_customer_failure_is_marked_not_used_for_update(self):
        router = make_router(keep_log=True)
        payment = make_payment(0)
        chosen = router.choose(payment)
        before = evidence_snapshot(router)

        router.record_result(
            {
                "payment_id": payment.payment_id,
                "gateway_id": chosen,
                "status": "FAILED",
                "failure_category": "CUSTOMER",
                "failure_reason": "INSUFFICIENT_FUNDS",
            }
        )

        outcome = router.outcomes[-1]
        self.assertFalse(outcome.used_for_update)
        self.assertEqual(outcome.note, "customer failure: not learned")
        self.assertEqual(outcome.outcome_status, "FAILED")
        self.assertEqual(outcome.gateway_id, chosen)
        self.assertEqual(evidence_snapshot(router), before)
        self.assertEqual(len(router.decisions), 1)
        self.assertEqual(len(router.outcomes), 1)

    def test_unknown_payment_outcome_is_logged_as_ignored(self):
        router = make_router(keep_log=True)
        router.record_result(
            {
                "payment_id": "missing",
                "gateway_id": "GW_A",
                "status": "FAILED",
                "failure_category": "GATEWAY",
            }
        )

        self.assertEqual(router.decisions, [])
        self.assertEqual(len(router.outcomes), 1)
        outcome = router.outcomes[0]
        self.assertEqual(outcome.payment_id, "missing")
        self.assertFalse(outcome.used_for_update)
        self.assertEqual(outcome.note, "unknown payment: ignored")

    def test_keep_log_false_sets_last_decision_without_appending(self):
        router = make_router(keep_log=False)
        payment = make_payment(0)
        chosen = router.choose(payment)

        self.assertIsNotNone(router.last_decision)
        self.assertEqual(router.last_decision.chosen, chosen)
        self.assertEqual(router.decisions, [])
        self.assertEqual(router.outcomes, [])

        router.record_result(
            {
                "payment_id": payment.payment_id,
                "gateway_id": chosen,
                "status": "SUCCESS",
                "failure_category": None,
            }
        )
        self.assertEqual(router.outcomes, [])

    def test_log_lengths_match_routed_payments(self):
        created = []

        def factory(gateways, router_seed):
            router = ThompsonRouter(
                gateways, "bandit_only", seed=router_seed, keep_log=True
            )
            created.append(router)
            return router

        payments = [
            Payment(f"upi_{index}", "UPI", 500, bank="HDFC")
            for index in range(30)
        ] + [
            Payment(f"unroutable_{index}", "Net Banking", 5, bank="HDFC")
            for index in range(5)
        ]
        result = run_evaluation(
            factory,
            payments,
            seed=42,
            pending_probability=1.0,
        )

        routed = sum(
            1 for record in result["records"] if record["gateway_id"] is not None
        )
        router = created[0]

        self.assertGreater(routed, 0)
        self.assertLess(routed, len(payments))
        self.assertEqual(len(router.decisions), routed)
        self.assertEqual(len(router.outcomes), routed)
        self.assertIs(router.last_decision, router.decisions[-1])


if __name__ == "__main__":
    unittest.main()
