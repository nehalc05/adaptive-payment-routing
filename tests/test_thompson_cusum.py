"""Tests for wiring the CUSUM detector into ThompsonRouter."""

import json
import unittest

from app.evaluation.evaluator import run_evaluation
from app.routing.cusum_detector import CusumDetector
from app.routing.payment import Payment
from app.routing.thompson_router import ThompsonRouter
from config.context_config import GATEWAY_IDS
from config.gateway_config import GATEWAY_SPECS, make_gateway


PROBABILITIES = {
    "GW_A": 0.95,
    "GW_B": 0.85,
    "GW_C": 0.75,
    "GW_D": 0.65,
    "GW_E": 0.55,
}

EXPECTED_CHOICES = (
    "GW_A",
    "GW_A",
    "GW_A",
    "GW_A",
    "GW_B",
    "GW_A",
    "GW_A",
    "GW_B",
    "GW_B",
    "GW_B",
    "GW_B",
    "GW_B",
)

EXPECTED_STATE = {
    "GW_A": (3.0, 5.7, 6.0),
    "GW_B": (3.0, 5.1, 6.0),
    "GW_C": (0.0, 0.0, 0.0),
    "GW_D": (0.0, 0.0, 0.0),
    "GW_E": (0.0, 0.0, 0.0),
}


class StubPredictor:
    """Returns fixed probabilities without training a real model."""

    def __init__(self, probabilities):
        self.probabilities = probabilities

    def predict(self, payment, gateway_id):
        return self.probabilities.get(gateway_id, 0.0)


class MutablePredictor:
    """Returns one settable probability to prove the stored value is used."""

    def __init__(self, value):
        self.value = value

    def predict(self, payment, gateway_id):
        return self.value


class RecordingDetector:
    """Records every update call and never raises an alarm."""

    def __init__(self):
        self.calls = []

    def update(self, gateway_id, p_expected, outcome):
        self.calls.append((gateway_id, p_expected, outcome))
        return None


def make_gateways(gateway_ids=None):
    """Build fresh gateways, optionally limited to the named ids."""
    wanted = set(GATEWAY_IDS if gateway_ids is None else gateway_ids)
    return [
        make_gateway(spec)
        for spec in GATEWAY_SPECS
        if spec["gateway_id"] in wanted
    ]


def make_payment(payment_id="p0", method="UPI", amount=500):
    return Payment(payment_id, method, amount, bank="HDFC", hour=12)


def success_result(payment_id, gateway_id):
    return {
        "payment_id": payment_id,
        "gateway_id": gateway_id,
        "status": "SUCCESS",
        "failure_category": None,
    }


def gateway_failure_result(payment_id, gateway_id):
    return {
        "payment_id": payment_id,
        "gateway_id": gateway_id,
        "status": "FAILED",
        "failure_category": "GATEWAY",
        "failure_reason": "GATEWAY_ERROR",
    }


def route_alternating(router, payments):
    """Route payments and feed alternating success/gateway failure results."""
    choices = []
    for index, payment in enumerate(payments):
        chosen = router.choose(payment)
        choices.append(chosen)
        if chosen is None:
            continue
        if index % 2 == 0:
            router.record_result(success_result(payment.payment_id, chosen))
        else:
            router.record_result(gateway_failure_result(payment.payment_id, chosen))
    return tuple(choices)


def evidence_snapshot(router):
    return {
        gateway_id: router.bandit.evidence(gateway_id)
        for gateway_id in GATEWAY_IDS
    }


class ThompsonCusumWiringTests(unittest.TestCase):
    """CUSUM observes only learned outcomes and acts on down alarms."""

    def assertEvidenceAlmostEqual(self, actual, expected):
        for actual_value, expected_value in zip(actual, expected):
            self.assertAlmostEqual(actual_value, expected_value)

    def assertSnapshotAlmostEqual(self, actual, expected):
        self.assertEqual(set(actual), set(expected))
        for gateway_id, expected_evidence in expected.items():
            self.assertEvidenceAlmostEqual(
                actual[gateway_id], expected_evidence
            )

    def test_without_detector_keeps_original_choices_and_state(self):
        router = ThompsonRouter(
            make_gateways(),
            "ml_bandit",
            seed=42,
            predictor=StubPredictor(PROBABILITIES),
            discount=1.0,
        )
        self.assertIsNone(router.cusum_detector)

        choices = route_alternating(
            router, [make_payment(f"p{i}") for i in range(12)]
        )

        self.assertEqual(choices, EXPECTED_CHOICES)
        self.assertSnapshotAlmostEqual(evidence_snapshot(router), EXPECTED_STATE)
        self.assertEqual(router.alarms, [])

        explicit_none = ThompsonRouter(
            make_gateways(),
            "ml_bandit",
            seed=42,
            predictor=StubPredictor(PROBABILITIES),
            discount=1.0,
            cusum_detector=None,
        )
        explicit_choices = route_alternating(
            explicit_none, [make_payment(f"p{i}") for i in range(12)]
        )
        self.assertEqual(explicit_choices, choices)
        self.assertSnapshotAlmostEqual(
            evidence_snapshot(explicit_none), EXPECTED_STATE
        )
        self.assertEqual(explicit_none.alarms, [])

    def test_high_threshold_detector_keeps_choices_and_rng_state(self):
        plain = ThompsonRouter(
            make_gateways(),
            "ml_bandit",
            seed=42,
            predictor=StubPredictor(PROBABILITIES),
            discount=1.0,
        )
        detected = ThompsonRouter(
            make_gateways(),
            "ml_bandit",
            seed=42,
            predictor=StubPredictor(PROBABILITIES),
            discount=1.0,
            cusum_detector=CusumDetector(drift=0.1, threshold=1e9),
        )

        plain_choices = route_alternating(
            plain, [make_payment(f"p{i}") for i in range(12)]
        )
        detected_choices = route_alternating(
            detected, [make_payment(f"p{i}") for i in range(12)]
        )

        self.assertEqual(detected_choices, plain_choices)
        self.assertSnapshotAlmostEqual(
            evidence_snapshot(detected), evidence_snapshot(plain)
        )
        self.assertEqual(detected._rng.getstate(), plain._rng.getstate())
        self.assertEqual(detected.alarms, [])
        self.assertTrue(
            any(
                state["down"] > 0.0 or state["up"] > 0.0
                for state in (
                    detected.cusum_detector.get_state(gateway_id)
                    for gateway_id in GATEWAY_IDS
                )
            )
        )

    def test_down_alarm_resets_only_the_alarmed_gateway(self):
        detector = CusumDetector(drift=0.1, threshold=1.0)
        router = ThompsonRouter(
            make_gateways(["GW_A"]),
            "ml_bandit",
            seed=42,
            predictor=StubPredictor({"GW_A": 0.8}),
            discount=1.0,
            cusum_detector=detector,
        )
        # Give another gateway evidence and detector state to prove it survives.
        router.bandit.update("GW_B", 1, 0.5)
        detector.update("GW_B", 0.8, 1)
        gw_b_evidence = router.bandit.evidence("GW_B")
        gw_b_detector = detector.get_state("GW_B")

        first = make_payment("p0")
        self.assertEqual(router.choose(first), "GW_A")
        router.record_result(gateway_failure_result(first.payment_id, "GW_A"))

        self.assertEqual(router.alarms, [])
        self.assertEvidenceAlmostEqual(
            router.bandit.evidence("GW_A"), (0.0, 0.8, 1.0)
        )
        self.assertAlmostEqual(detector.get_state("GW_A")["down"], 0.7)

        second = make_payment("p1")
        self.assertEqual(router.choose(second), "GW_A")
        router.record_result(gateway_failure_result(second.payment_id, "GW_A"))

        self.assertEqual(len(router.alarms), 1)
        alarm = router.alarms[0]
        self.assertEqual(
            set(alarm.to_dict()),
            {
                "payment_id",
                "gateway_id",
                "direction",
                "statistic",
                "run_length",
                "outcome_index",
                "action",
            },
        )
        self.assertEqual(alarm.payment_id, "p1")
        self.assertEqual(alarm.gateway_id, "GW_A")
        self.assertEqual(alarm.direction, "down")
        self.assertAlmostEqual(alarm.statistic, 1.4)
        self.assertEqual(alarm.run_length, 2)
        self.assertEqual(alarm.outcome_index, 2)
        self.assertEqual(alarm.action, "reset")

        self.assertEqual(router.bandit.evidence("GW_A"), (0.0, 0.0, 0.0))
        self.assertEqual(router.bandit.evidence("GW_B"), gw_b_evidence)
        self.assertEqual(
            detector.get_state("GW_A"),
            {"down": 0.0, "up": 0.0, "down_run": 0, "up_run": 0},
        )
        self.assertEqual(detector.get_state("GW_B"), gw_b_detector)
        # Alarms are recorded even when keep_log is False.
        self.assertEqual(router.decisions, [])
        self.assertEqual(router.outcomes, [])

    def test_up_alarm_is_recorded_without_resetting_bandit_state(self):
        detector = CusumDetector(drift=0.1, threshold=1.0)
        router = ThompsonRouter(
            make_gateways(["GW_A"]),
            "ml_bandit",
            seed=42,
            predictor=StubPredictor({"GW_A": 0.8}),
            discount=1.0,
            cusum_detector=detector,
        )

        for index in range(10):
            payment = make_payment(f"p{index}")
            self.assertEqual(router.choose(payment), "GW_A")
            router.record_result(success_result(payment.payment_id, "GW_A"))
        self.assertEqual(router.alarms, [])

        alarm_payment = make_payment("p10")
        self.assertEqual(router.choose(alarm_payment), "GW_A")
        router.record_result(
            success_result(alarm_payment.payment_id, "GW_A")
        )

        self.assertEqual(len(router.alarms), 1)
        alarm = router.alarms[0]
        self.assertEqual(alarm.payment_id, "p10")
        self.assertEqual(alarm.gateway_id, "GW_A")
        self.assertEqual(alarm.direction, "up")
        self.assertAlmostEqual(alarm.statistic, 1.1)
        self.assertEqual(alarm.run_length, 11)
        self.assertEqual(alarm.outcome_index, 11)
        self.assertEqual(alarm.action, "logged_only")

        self.assertEvidenceAlmostEqual(
            router.bandit.evidence("GW_A"), (11.0, 8.8, 11.0)
        )
        self.assertEqual(
            detector.get_state("GW_A"),
            {"down": 0.0, "up": 0.0, "down_run": 0, "up_run": 0},
        )

    def test_cusum_uses_stored_expected_probability(self):
        predictor = MutablePredictor(0.8)
        detector = RecordingDetector()
        router = ThompsonRouter(
            make_gateways(["GW_A"]),
            "ml_bandit",
            seed=42,
            predictor=predictor,
            discount=1.0,
            cusum_detector=detector,
        )

        first = make_payment("p0")
        self.assertEqual(router.choose(first), "GW_A")
        predictor.value = 0.1
        router.record_result(success_result(first.payment_id, "GW_A"))
        self.assertEqual(detector.calls, [("GW_A", 0.8, 1)])

        second = make_payment("p1")
        self.assertEqual(router.choose(second), "GW_A")
        predictor.value = 0.9
        router.record_result(gateway_failure_result(second.payment_id, "GW_A"))
        self.assertEqual(detector.calls[-1], ("GW_A", 0.1, 0))

    def test_ignored_outcomes_never_reach_detector(self):
        detector = RecordingDetector()
        router = ThompsonRouter(
            make_gateways(),
            "ml_bandit",
            seed=42,
            predictor=StubPredictor(PROBABILITIES),
            discount=1.0,
            cusum_detector=detector,
        )

        # Unknown payment id.
        router.record_result(success_result("missing", "GW_A"))

        # Unroutable payment.
        unroutable = make_payment(
            "unroutable", method="Net Banking", amount=5
        )
        self.assertIsNone(router.choose(unroutable))
        router.record_result(success_result(unroutable.payment_id, "GW_A"))

        # Customer failure.
        customer = make_payment("customer")
        customer_gateway = router.choose(customer)
        router.record_result(
            {
                "payment_id": customer.payment_id,
                "gateway_id": customer_gateway,
                "status": "FAILED",
                "failure_category": "CUSTOMER",
                "failure_reason": "INSUFFICIENT_FUNDS",
            }
        )

        # Other non-gateway failure.
        other = make_payment("other")
        other_gateway = router.choose(other)
        router.record_result(
            {
                "payment_id": other.payment_id,
                "gateway_id": other_gateway,
                "status": "FAILED",
                "failure_category": "UNKNOWN_OUTCOME",
                "failure_reason": "TIMEOUT",
            }
        )

        self.assertEqual(detector.calls, [])
        self.assertEqual(router.alarms, [])

    def test_duplicate_outcome_reaches_detector_once(self):
        detector = RecordingDetector()
        router = ThompsonRouter(
            make_gateways(["GW_A"]),
            "ml_bandit",
            seed=42,
            predictor=StubPredictor({"GW_A": 0.8}),
            discount=1.0,
            cusum_detector=detector,
        )
        payment = make_payment("p0")
        chosen = router.choose(payment)
        result = success_result(payment.payment_id, chosen)

        router.record_result(result)
        router.record_result(result)

        self.assertEqual(detector.calls, [("GW_A", 0.8, 1)])
        self.assertEvidenceAlmostEqual(
            router.bandit.evidence("GW_A"), (1.0, 0.8, 1.0)
        )
        self.assertEqual(router.alarms, [])

    def test_pending_and_unknown_wait_and_count_once(self):
        detector = RecordingDetector()
        router = ThompsonRouter(
            make_gateways(["GW_A"]),
            "ml_bandit",
            seed=42,
            predictor=StubPredictor({"GW_A": 0.8}),
            discount=1.0,
            cusum_detector=detector,
        )

        pending = make_payment("pending")
        self.assertEqual(router.choose(pending), "GW_A")
        router.record_result(
            {
                "payment_id": pending.payment_id,
                "gateway_id": "GW_A",
                "status": "PENDING",
                "failure_category": None,
            }
        )

        unknown = make_payment("unknown")
        self.assertEqual(router.choose(unknown), "GW_A")
        router.record_result(
            {
                "payment_id": unknown.payment_id,
                "gateway_id": "GW_A",
                "status": "UNKNOWN",
                "failure_category": "UNKNOWN_OUTCOME",
                "failure_reason": "TIMEOUT",
            }
        )

        self.assertEqual(detector.calls, [])
        self.assertIn(pending.payment_id, router._routed)
        self.assertIn(unknown.payment_id, router._routed)

        router.record_result(success_result(pending.payment_id, "GW_A"))
        router.record_result(
            gateway_failure_result(unknown.payment_id, "GW_A")
        )
        self.assertEqual(
            detector.calls, [("GW_A", 0.8, 1), ("GW_A", 0.8, 0)]
        )

        # A duplicate final callback must not reach the detector again.
        router.record_result(success_result(pending.payment_id, "GW_A"))
        router.record_result(
            gateway_failure_result(unknown.payment_id, "GW_A")
        )
        self.assertEqual(
            detector.calls, [("GW_A", 0.8, 1), ("GW_A", 0.8, 0)]
        )

    def test_evaluator_delayed_outcomes_reach_detector_once_each(self):
        detector = RecordingDetector()
        created = []

        def factory(gateways, router_seed):
            router = ThompsonRouter(
                gateways,
                "bandit_only",
                seed=router_seed,
                cusum_detector=detector,
            )
            created.append(router)
            return router

        payments = [make_payment(f"eval{i}") for i in range(40)]
        run = run_evaluation(
            factory,
            payments,
            seed=42,
            pending_probability=1.0,
        )

        expected_updates = sum(
            1
            for record in run["records"]
            if record["gateway_id"] is not None
            and (
                record["status"] == "SUCCESS"
                or (
                    record["status"] == "FAILED"
                    and record["failure_category"] == "GATEWAY"
                )
            )
        )

        self.assertEqual(len(created), 1)
        self.assertGreater(expected_updates, 0)
        self.assertEqual(len(detector.calls), expected_updates)


class ThompsonCusumAlarmLoggingTests(unittest.TestCase):
    """Alarms are structured, indexed, summarised and logging-neutral."""

    def test_alarm_to_dict_is_json_safe_and_has_required_fields(self):
        detector = CusumDetector(drift=0.1, threshold=1.0)
        router = ThompsonRouter(
            make_gateways(["GW_A"]),
            "ml_bandit",
            seed=42,
            predictor=StubPredictor({"GW_A": 0.8}),
            discount=1.0,
            cusum_detector=detector,
        )
        for payment_id in ("p0", "p1"):
            payment = make_payment(payment_id)
            self.assertEqual(router.choose(payment), "GW_A")
            router.record_result(gateway_failure_result(payment_id, "GW_A"))

        alarms = router.get_alarms()
        self.assertIsInstance(alarms, tuple)
        self.assertEqual(len(alarms), 1)
        alarm = alarms[0]
        payload = alarm.to_dict()

        self.assertEqual(json.loads(json.dumps(payload)), payload)
        self.assertEqual(
            set(payload),
            {
                "payment_id",
                "gateway_id",
                "direction",
                "statistic",
                "run_length",
                "outcome_index",
                "action",
            },
        )
        self.assertEqual(payload["payment_id"], "p1")
        self.assertEqual(payload["gateway_id"], "GW_A")
        self.assertEqual(payload["direction"], "down")
        self.assertEqual(payload["statistic"], round(payload["statistic"], 6))
        self.assertAlmostEqual(payload["statistic"], 1.4)
        self.assertEqual(payload["run_length"], 2)
        self.assertEqual(payload["outcome_index"], 2)
        self.assertEqual(payload["action"], "reset")

        with self.assertRaises(TypeError):
            alarms[0] = None

    def test_action_matches_direction(self):
        detector = CusumDetector(drift=0.1, threshold=0.05)
        router = ThompsonRouter(
            make_gateways(["GW_A"]),
            "ml_bandit",
            seed=42,
            predictor=StubPredictor({"GW_A": 0.8}),
            discount=1.0,
            cusum_detector=detector,
        )

        failed = make_payment("p0")
        self.assertEqual(router.choose(failed), "GW_A")
        router.record_result(gateway_failure_result(failed.payment_id, "GW_A"))

        succeeded = make_payment("p1")
        self.assertEqual(router.choose(succeeded), "GW_A")
        router.record_result(success_result(succeeded.payment_id, "GW_A"))

        alarms = router.get_alarms()
        self.assertEqual(
            [alarm.direction for alarm in alarms], ["down", "up"]
        )
        self.assertEqual([alarm.action for alarm in alarms], ["reset", "logged_only"])
        self.assertEqual([alarm.outcome_index for alarm in alarms], [1, 2])
        self.assertAlmostEqual(router.bandit.evidence("GW_A")[0], 1.0)

    def test_outcome_index_ignores_customer_failures_and_duplicates(self):
        detector = CusumDetector(drift=0.1, threshold=0.05)
        router = ThompsonRouter(
            make_gateways(["GW_A"]),
            "ml_bandit",
            seed=42,
            predictor=StubPredictor({"GW_A": 0.8}),
            discount=1.0,
            cusum_detector=detector,
        )

        customer = make_payment("customer")
        self.assertEqual(router.choose(customer), "GW_A")
        router.record_result(
            {
                "payment_id": customer.payment_id,
                "gateway_id": "GW_A",
                "status": "FAILED",
                "failure_category": "CUSTOMER",
                "failure_reason": "INSUFFICIENT_FUNDS",
            }
        )

        first = make_payment("p1")
        self.assertEqual(router.choose(first), "GW_A")
        first_result = success_result(first.payment_id, "GW_A")
        router.record_result(first_result)
        router.record_result(first_result)

        second = make_payment("p2")
        self.assertEqual(router.choose(second), "GW_A")
        router.record_result(gateway_failure_result(second.payment_id, "GW_A"))

        third = make_payment("p3")
        self.assertEqual(router.choose(third), "GW_A")
        third_result = gateway_failure_result(third.payment_id, "GW_A")
        router.record_result(third_result)
        router.record_result(third_result)

        alarms = router.get_alarms()
        self.assertEqual(
            [(alarm.payment_id, alarm.outcome_index) for alarm in alarms],
            [("p1", 1), ("p2", 2), ("p3", 3)],
        )
        self.assertEqual(
            [alarm.direction for alarm in alarms], ["up", "down", "down"]
        )

    def test_alarm_summary_counts_and_is_empty_with_no_alarms(self):
        detector = CusumDetector(drift=0.1, threshold=0.05)
        router = ThompsonRouter(
            make_gateways(["GW_A", "GW_B"]),
            "ml_bandit",
            seed=42,
            predictor=StubPredictor({"GW_A": 0.8, "GW_B": 0.6}),
            discount=1.0,
            cusum_detector=detector,
        )
        self.assertEqual(router.alarm_summary(), {})

        gw_a_payment = Payment(
            "a0", "Net Banking", 500, bank="HDFC", hour=12
        )
        gw_b_payment = Payment(
            "b0", "Cards", 150000, bank="HDFC", hour=12
        )

        for index, (payment, result) in enumerate(
            [
                (gw_a_payment, gateway_failure_result("a0", "GW_A")),
                (
                    Payment("a1", "Net Banking", 500, bank="HDFC", hour=12),
                    gateway_failure_result("a1", "GW_A"),
                ),
                (
                    Payment("a2", "Net Banking", 500, bank="HDFC", hour=12),
                    success_result("a2", "GW_A"),
                ),
                (gw_b_payment, gateway_failure_result("b0", "GW_B")),
            ]
        ):
            expected_gateway = "GW_B" if index == 3 else "GW_A"
            self.assertEqual(router.choose(payment), expected_gateway)
            router.record_result(result)

        self.assertEqual(
            router.alarm_summary(),
            {
                "GW_A": {"down": 2, "up": 1},
                "GW_B": {"down": 1, "up": 0},
            },
        )
        self.assertEqual(len(router.get_alarms()), 4)

    def test_keep_log_on_and_off_give_identical_alarms_and_choices(self):
        probabilities = {gateway_id: 0.8 for gateway_id in GATEWAY_IDS}
        logged = ThompsonRouter(
            make_gateways(),
            "ml_bandit",
            seed=42,
            predictor=StubPredictor(probabilities),
            discount=1.0,
            keep_log=True,
            cusum_detector=CusumDetector(drift=0.1, threshold=0.05),
        )
        silent = ThompsonRouter(
            make_gateways(),
            "ml_bandit",
            seed=42,
            predictor=StubPredictor(probabilities),
            discount=1.0,
            keep_log=False,
            cusum_detector=CusumDetector(drift=0.1, threshold=0.05),
        )
        payments = [make_payment(f"log{i}") for i in range(20)]

        logged_choices = route_alternating(logged, payments)
        silent_choices = route_alternating(silent, payments)

        self.assertEqual(logged_choices, silent_choices)
        self.assertGreater(len(logged.get_alarms()), 0)
        self.assertEqual(logged.get_alarms(), silent.get_alarms())
        self.assertEqual(
            [alarm.to_dict() for alarm in logged.get_alarms()],
            [alarm.to_dict() for alarm in silent.get_alarms()],
        )
        self.assertEqual(
            evidence_snapshot(logged), evidence_snapshot(silent)
        )
        self.assertEqual(logged._rng.getstate(), silent._rng.getstate())
        self.assertEqual(logged.decisions == [], False)
        self.assertEqual(silent.decisions, [])
        self.assertEqual(silent.outcomes, [])


if __name__ == "__main__":
    unittest.main()
