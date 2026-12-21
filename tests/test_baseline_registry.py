"""Tests for the baseline router registry."""

import unittest

from app.routing.base import Router
from app.routing.payment import Payment
from app.routing.registry import BASELINE_ROUTERS
from config.gateway_config import GATEWAY_SPECS, make_gateway


def fresh_gateways():
    """Build new Gateway objects from the configured specs."""
    return [make_gateway(spec) for spec in GATEWAY_SPECS]


class BaselineRegistryTests(unittest.TestCase):
    """The registry exposes the three baselines through one interface."""

    def setUp(self):
        self.gateways = fresh_gateways()

    def test_has_exactly_the_three_baselines(self):
        self.assertEqual(
            set(BASELINE_ROUTERS), {"random", "round_robin", "static_rules"}
        )

    def test_each_factory_returns_a_router_with_matching_name(self):
        for name, factory in BASELINE_ROUTERS.items():
            router = factory(self.gateways, 42)
            self.assertIsInstance(router, Router)
            self.assertEqual(router.name, name)

    def test_every_baseline_only_picks_eligible_gateways(self):
        gateways_by_id = {gateway.gateway_id: gateway for gateway in self.gateways}

        payments = []
        index = 0
        for method in ("UPI", "Cards", "Net Banking"):
            for amount in (1, 5, 500, 150000, 250000):
                payments.append(Payment(f"p{index}", method, amount))
                index += 1

        for name, factory in BASELINE_ROUTERS.items():
            router = factory(self.gateways, 7)
            for payment in payments:
                chosen = router.choose(payment)
                if chosen is None:
                    continue
                self.assertTrue(
                    gateways_by_id[chosen].supports_transaction(
                        payment.payment_method, payment.amount
                    ),
                    f"{name} picked ineligible gateway {chosen}",
                )

    def test_factories_return_new_objects_each_time(self):
        for factory in BASELINE_ROUTERS.values():
            self.assertIsNot(factory(self.gateways, 1), factory(self.gateways, 1))


if __name__ == "__main__":
    unittest.main()
