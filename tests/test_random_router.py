"""Tests for the random baseline router."""

import unittest

from app.routing.payment import Payment
from app.routing.random_router import RandomRouter
from app.simulation.world import build_world
from config.gateway_config import GATEWAY_SPECS, make_gateway


def fresh_gateways():
    """Build new Gateway objects from the configured specs."""
    return [make_gateway(spec) for spec in GATEWAY_SPECS]


class RandomRouterTests(unittest.TestCase):
    """The random router is reproducible and only picks eligible gateways."""

    def setUp(self):
        self.gateways = fresh_gateways()
        self.payments = [Payment(f"pay_{i}", "UPI", 500) for i in range(50)]

    def _choices(self, seed, payments=None):
        """Run a list of payments through a router with the given seed."""
        router = RandomRouter(self.gateways, seed)
        return [router.choose(payment) for payment in (payments or self.payments)]

    def test_same_seed_gives_same_choices(self):
        self.assertEqual(self._choices(7), self._choices(7))

    def test_different_seed_gives_different_choices(self):
        self.assertNotEqual(self._choices(7), self._choices(8))

    def test_only_eligible_gateways_are_used_for_upi(self):
        used = set(self._choices(42))
        # GW_C does not support UPI, so it must never appear.
        self.assertEqual(used, {"GW_A", "GW_B", "GW_D", "GW_E"})
        self.assertNotIn("GW_C", used)

    def test_never_returns_an_ineligible_gateway(self):
        mix = []
        index = 0
        for method in ("UPI", "Cards", "Net Banking", "upi", "cards"):
            for amount in (1, 5, 500, 150000, 250000):
                mix.append(Payment(f"pay_{index}", method, amount))
                index += 1

        router = RandomRouter(self.gateways, seed=3)
        gateways_by_id = {gateway.gateway_id: gateway for gateway in self.gateways}

        routed = 0
        for payment in mix:
            chosen = router.choose(payment)
            if chosen is None:
                continue
            routed += 1
            self.assertTrue(
                gateways_by_id[chosen].supports_transaction(
                    payment.payment_method, payment.amount
                )
            )
        self.assertGreater(routed, 0)

    def test_never_draws_from_a_simulator(self):
        world = build_world(seed=42)
        before = [simulator._rng.getstate() for simulator in world.simulators]

        router = RandomRouter(world.gateways, seed=1)
        router.choose(Payment("pay_1", "UPI", 500))

        after = [simulator._rng.getstate() for simulator in world.simulators]
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
