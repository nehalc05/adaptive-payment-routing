"""Tests for the fair evaluation loop."""

import unittest

from app.evaluation.evaluator import compare_routers, run_evaluation
from app.evaluation.payments import generate_payments
from app.evaluation.scenarios import disruption_scenario, stable_scenario
from app.gateways.failure_reasons import TIMEOUT
from app.gateways.payment_status import FAILED, PENDING, SUCCESS, UNKNOWN
from app.routing.base import Router
from app.routing.payment import Payment
from app.routing.registry import BASELINE_ROUTERS


def timeout_outage_scenario(world, total_seconds):
    """Put GW_B into a TIMEOUT outage from the start."""
    world.schedule.add_event(0, "GW_B", "start_outage", mode=TIMEOUT)


class AlwaysGatewayBRouter(Router):
    """Test router that sends everything it can to GW_B."""

    name = "always_gw_b"

    def __init__(self, gateways):
        super().__init__(gateways)
        self.results = []

    def select(self, payment, candidates):
        for gateway in candidates:
            if gateway.gateway_id == "GW_B":
                return "GW_B"
        return candidates[0].gateway_id

    def record_result(self, result):
        self.results.append(result)


class RecordingRouter(Router):
    """Test router that records the payment ids it is asked to route."""

    name = "recording"

    def __init__(self, gateways):
        super().__init__(gateways)
        self.seen_payment_ids = []

    def choose(self, payment):
        self.seen_payment_ids.append(payment.payment_id)
        return super().choose(payment)

    def select(self, payment, candidates):
        return candidates[0].gateway_id


class EvaluatorCorrectnessTests(unittest.TestCase):
    """Records and metrics describe what really happened."""

    def setUp(self):
        self.payments = generate_payments(120, seed=42)

    def test_one_record_per_payment_in_order(self):
        result = run_evaluation(BASELINE_ROUTERS["static_rules"], self.payments, seed=42)
        self.assertEqual(
            [record["payment_id"] for record in result["records"]],
            [payment.payment_id for payment in self.payments],
        )

    def test_drain_finishes_every_routed_payment(self):
        result = run_evaluation(
            BASELINE_ROUTERS["random"],
            self.payments,
            seed=42,
            pending_probability=1.0,
        )
        self.assertEqual(result["metrics"]["unresolved"], 0)
        for record in result["records"]:
            if record["gateway_id"] is not None:
                self.assertIn(record["status"], (SUCCESS, FAILED))

    def test_accounting_adds_up(self):
        for factory in BASELINE_ROUTERS.values():
            metrics = run_evaluation(factory, self.payments, seed=42)["metrics"]
            self.assertEqual(
                metrics["successes"] + metrics["failures"] + metrics["unresolved"],
                metrics["routed"],
            )
            self.assertEqual(
                metrics["routed"] + metrics["unroutable"], metrics["total_payments"]
            )

    def test_baselines_have_no_ineligible_rejections(self):
        for factory in BASELINE_ROUTERS.values():
            metrics = run_evaluation(factory, self.payments, seed=42)["metrics"]
            self.assertEqual(metrics["ineligible_rejections"], 0)

    def test_fee_is_charged_only_on_success(self):
        result = run_evaluation(BASELINE_ROUTERS["random"], self.payments, seed=42)
        for record in result["records"]:
            if record["status"] == SUCCESS:
                self.assertGreater(record["transaction_fee"], 0)
            elif record["status"] is not None:
                self.assertEqual(record["transaction_fee"], 0.0)

    def test_unroutable_payment_is_recorded_and_not_sent(self):
        payments = [Payment("p1", "Net Banking", 5), Payment("p2", "UPI", 500)]
        result = run_evaluation(BASELINE_ROUTERS["static_rules"], payments, seed=42)

        record = result["records"][0]
        self.assertEqual(record["payment_id"], "p1")
        self.assertIsNone(record["gateway_id"])
        self.assertIsNone(record["status"])
        self.assertIsNone(record["latency_ms"])
        self.assertEqual(result["metrics"]["unroutable"], 1)

    def test_bad_tick_raises(self):
        for bad_tick in (0, -1):
            with self.assertRaises(ValueError):
                run_evaluation(
                    BASELINE_ROUTERS["random"], self.payments, tick_seconds=bad_tick
                )
        with self.assertRaises(TypeError):
            run_evaluation(
                BASELINE_ROUTERS["random"], self.payments, tick_seconds="fast"
            )


class EvaluatorPendingAndUnknownTests(unittest.TestCase):
    """Pending and UNKNOWN payments are counted once with their final outcome."""

    def test_timeout_outage_payments(self):
        payments = [Payment(f"p{i}", "UPI", 500) for i in range(60)]
        created = []

        def factory(gateways, router_seed):
            router = AlwaysGatewayBRouter(gateways)
            created.append(router)
            return router

        result = run_evaluation(
            factory, payments, seed=42, scenario=timeout_outage_scenario
        )
        metrics = result["metrics"]

        self.assertEqual(metrics["successes"], 0)
        # Every payment was either a customer failure or a timeout.
        self.assertEqual(metrics["timeouts"] + metrics["customer_failures"], 60)
        self.assertEqual(metrics["unresolved"], 0)
        for record in result["records"]:
            if record["was_unknown"]:
                self.assertEqual(record["status"], FAILED)

        # The router saw each transaction first as UNKNOWN/PENDING and later
        # exactly once as its final outcome.
        statuses_by_transaction = {}
        for result_item in created[0].results:
            transaction_id = result_item["transaction_id"]
            if transaction_id is None:
                continue
            statuses_by_transaction.setdefault(transaction_id, []).append(
                result_item["status"]
            )

        self.assertTrue(statuses_by_transaction)
        for statuses in statuses_by_transaction.values():
            self.assertEqual(len(statuses), 2)
            self.assertIn(statuses[0], (UNKNOWN, PENDING))
            self.assertIn(statuses[1], (SUCCESS, FAILED))

        # Results handed to the router never leak private fields.
        for result_item in created[0].results:
            self.assertFalse([key for key in result_item if key.startswith("_")])


class EvaluatorFairnessTests(unittest.TestCase):
    """The inputs are identical for every router, so results are comparable."""

    def setUp(self):
        self.payments = generate_payments(200, seed=42)

    def test_same_router_and_inputs_give_identical_results(self):
        for factory in BASELINE_ROUTERS.values():
            first = run_evaluation(
                factory, self.payments, seed=42, scenario=disruption_scenario
            )
            second = run_evaluation(
                factory, self.payments, seed=42, scenario=disruption_scenario
            )
            self.assertEqual(first["records"], second["records"])
            self.assertEqual(first["metrics"], second["metrics"])

    def test_evaluation_order_does_not_change_results(self):
        forward = compare_routers(
            BASELINE_ROUTERS, self.payments, seed=42, scenario=disruption_scenario
        )
        reversed_factories = dict(reversed(list(BASELINE_ROUTERS.items())))
        backward = compare_routers(
            reversed_factories, self.payments, seed=42, scenario=disruption_scenario
        )
        for name in BASELINE_ROUTERS:
            self.assertEqual(forward[name], backward[name])

    def test_every_router_sees_the_same_payments(self):
        created = []

        def factory(gateways, router_seed):
            router = RecordingRouter(gateways)
            created.append(router)
            return router

        run_evaluation(factory, self.payments, seed=42, scenario=disruption_scenario)
        run_evaluation(factory, self.payments, seed=42, scenario=stable_scenario)

        expected = [payment.payment_id for payment in self.payments]
        for router in created:
            self.assertEqual(router.seen_payment_ids, expected)

    def test_unroutable_set_is_identical_across_routers(self):
        unroutable_sets = []
        for factory in BASELINE_ROUTERS.values():
            result = run_evaluation(factory, self.payments, seed=42)
            unroutable_sets.append(
                frozenset(
                    record["payment_id"]
                    for record in result["records"]
                    if record["gateway_id"] is None
                )
            )
        self.assertEqual(len(set(unroutable_sets)), 1)

    def test_payment_list_is_not_modified(self):
        before = list(self.payments)
        run_evaluation(BASELINE_ROUTERS["random"], self.payments, seed=42)
        self.assertEqual(self.payments, before)

    def test_router_gets_plain_gateways(self):
        created = []

        def factory(gateways, router_seed):
            router = BASELINE_ROUTERS["static_rules"](gateways, router_seed)
            created.append(router)
            return router

        run_evaluation(factory, self.payments, seed=42)
        for gateway in created[0].gateways:
            self.assertFalse(hasattr(gateway, "current_success_rate"))
            self.assertFalse(hasattr(gateway, "outage_mode"))

    def test_static_and_round_robin_ignore_the_scenario(self):
        # These routers cannot see the scenario, so their choices never change.
        for factory in (
            BASELINE_ROUTERS["static_rules"],
            BASELINE_ROUTERS["round_robin"],
        ):
            stable = run_evaluation(
                factory, self.payments, seed=42, scenario=stable_scenario
            )
            disruption = run_evaluation(
                factory, self.payments, seed=42, scenario=disruption_scenario
            )
            self.assertEqual(
                [record["gateway_id"] for record in stable["records"]],
                [record["gateway_id"] for record in disruption["records"]],
            )

    def test_different_seed_changes_outcomes(self):
        first = run_evaluation(BASELINE_ROUTERS["static_rules"], self.payments, seed=42)
        second = run_evaluation(BASELINE_ROUTERS["static_rules"], self.payments, seed=7)
        self.assertNotEqual(first["records"], second["records"])

    def test_static_router_suffers_in_disruption(self):
        payments = generate_payments(1200, seed=42)
        stable = run_evaluation(
            BASELINE_ROUTERS["static_rules"], payments, seed=42, scenario=stable_scenario
        )
        disruption = run_evaluation(
            BASELINE_ROUTERS["static_rules"], payments, seed=42, scenario=disruption_scenario
        )
        self.assertLessEqual(
            disruption["metrics"]["success_rate"],
            stable["metrics"]["success_rate"] - 0.10,
        )


if __name__ == "__main__":
    unittest.main()
