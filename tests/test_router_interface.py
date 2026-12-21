"""Tests for the common router interface and the Payment type."""

import unittest
from dataclasses import FrozenInstanceError

from app.gateways.gateway import Gateway
from app.gateways.performance import GatewayPerformance
from app.gateways.simulator import GatewaySimulator
from app.routing.base import Router
from app.routing.payment import Payment
from app.simulation.world import build_world
from config.gateway_config import GATEWAY_SPECS, make_gateway


def fresh_gateways():
    """Build new Gateway objects from the configured specs."""
    return [make_gateway(spec) for spec in GATEWAY_SPECS]


class FirstCandidateRouter(Router):
    """Test-only strategy that always picks the first eligible gateway."""

    name = "first_candidate"

    def __init__(self, gateways):
        super().__init__(gateways)
        self.seen_candidates = []

    def select(self, payment, candidates):
        self.seen_candidates.append(
            [gateway.gateway_id for gateway in candidates]
        )
        return candidates[0].gateway_id


class FixedChoiceRouter(Router):
    """Test-only strategy that returns a fixed gateway id."""

    def __init__(self, gateways, gateway_id):
        super().__init__(gateways)
        self.fixed_gateway_id = gateway_id

    def select(self, payment, candidates):
        return self.fixed_gateway_id


class PaymentTests(unittest.TestCase):
    """Payment validates its fields, normalizes the method and is immutable."""

    def test_method_names_are_normalized(self):
        for raw, expected in (
            ("upi", "UPI"),
            (" UPI ", "UPI"),
            ("Upi", "UPI"),
            ("cards", "Cards"),
            ("net banking", "Net Banking"),
        ):
            self.assertEqual(Payment("pay_1", raw, 100).payment_method, expected)

    def test_invalid_values_are_rejected(self):
        with self.assertRaises(TypeError):
            Payment(123, "UPI", 100)
        with self.assertRaises(ValueError):
            Payment("", "UPI", 100)
        with self.assertRaises(ValueError):
            Payment("   ", "UPI", 100)
        with self.assertRaises(TypeError):
            Payment("pay_1", "UPI", True)
        with self.assertRaises(TypeError):
            Payment("pay_1", "UPI", "100")
        with self.assertRaises(ValueError):
            Payment("pay_1", "UPI", 0)
        with self.assertRaises(ValueError):
            Payment("pay_1", "UPI", -5)

    def test_payment_is_immutable(self):
        payment = Payment("pay_1", "UPI", 100)
        with self.assertRaises(FrozenInstanceError):
            payment.amount = 200


class RouterInterfaceTests(unittest.TestCase):
    """The base Router filters, delegates and validates the strategy answer."""

    def setUp(self):
        self.gateways = fresh_gateways()

    def test_eligible_gateways_follow_rules_and_order(self):
        router = FirstCandidateRouter(self.gateways)
        cases = [
            ("Net Banking", 500, ["GW_A", "GW_C", "GW_D"]),
            ("Cards", 150000, ["GW_B", "GW_C", "GW_E"]),
            ("UPI", 500, ["GW_A", "GW_B", "GW_D", "GW_E"]),
        ]
        for method, amount, expected in cases:
            payment = Payment("pay_1", method, amount)
            ids = [gateway.gateway_id for gateway in router.eligible_gateways(payment)]
            self.assertEqual(ids, expected)

    def test_choose_returns_none_and_skips_select(self):
        router = FirstCandidateRouter(self.gateways)
        # Net Banking 5 is below every Net Banking gateway's minimum.
        self.assertIsNone(router.choose(Payment("pay_1", "Net Banking", 5)))
        self.assertEqual(router.seen_candidates, [])

    def test_select_receives_only_eligible_gateways(self):
        router = FirstCandidateRouter(self.gateways)
        gateway_id = router.choose(Payment("pay_1", "UPI", 500))
        self.assertEqual(gateway_id, "GW_A")
        self.assertEqual(router.seen_candidates, [["GW_A", "GW_B", "GW_D", "GW_E"]])

    def test_strategy_cannot_return_ineligible_gateway(self):
        # GW_C does not support UPI.
        router = FixedChoiceRouter(self.gateways, "GW_C")
        with self.assertRaises(ValueError):
            router.choose(Payment("pay_1", "UPI", 500))

    def test_strategy_cannot_return_unknown_gateway(self):
        router = FixedChoiceRouter(self.gateways, "NO_SUCH_GATEWAY")
        with self.assertRaises(ValueError):
            router.choose(Payment("pay_1", "UPI", 500))

    def test_base_select_raises_not_implemented(self):
        router = Router(self.gateways)
        with self.assertRaises(NotImplementedError):
            router.choose(Payment("pay_1", "UPI", 500))

    def test_choose_does_not_touch_simulator_random_state(self):
        world = build_world(seed=42)
        before = [simulator._rng.getstate() for simulator in world.simulators]

        router = FirstCandidateRouter(world.gateways)
        router.choose(Payment("pay_1", "UPI", 500))

        after = [simulator._rng.getstate() for simulator in world.simulators]
        self.assertEqual(before, after)

    def test_router_holds_no_simulators_or_performance_objects(self):
        world = build_world(seed=42)
        router = FirstCandidateRouter(world.gateways)

        self.assertFalse(hasattr(router, "simulators"))
        self.assertFalse(hasattr(router, "performances"))
        for value in vars(router).values():
            self.assertNotIsInstance(value, GatewaySimulator)
            self.assertNotIsInstance(value, GatewayPerformance)
        for gateway in router.gateways:
            self.assertIsInstance(gateway, Gateway)

    def test_record_result_accepts_result_and_does_nothing(self):
        router = FirstCandidateRouter(self.gateways)
        state_before = dict(vars(router))
        self.assertIsNone(router.record_result({"status": "SUCCESS"}))
        self.assertEqual(vars(router), state_before)

    def test_duplicate_gateway_ids_are_rejected(self):
        duplicated = self.gateways + [make_gateway(GATEWAY_SPECS[0])]
        with self.assertRaises(ValueError):
            FirstCandidateRouter(duplicated)

    def test_router_does_not_change_the_given_list(self):
        original = fresh_gateways()
        snapshot = list(original)

        router = FirstCandidateRouter(original)

        self.assertIsNot(router.gateways, original)
        self.assertEqual(original, snapshot)

        # The router works on its own copy.
        router.gateways.pop()
        self.assertEqual(len(original), len(snapshot))


if __name__ == "__main__":
    unittest.main()
