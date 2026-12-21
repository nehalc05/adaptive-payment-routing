"""Tests for the static rule baseline router."""

import unittest

from app.gateways.gateway import Gateway
from app.routing.payment import Payment
from app.routing.static_router import StaticRuleRouter
from config.gateway_config import GATEWAY_SPECS, make_gateway


def fresh_gateways():
    """Build new Gateway objects from the configured specs."""
    return [make_gateway(spec) for spec in GATEWAY_SPECS]


class StaticRuleRouterTests(unittest.TestCase):
    """The static router always trusts the configured numbers."""

    def setUp(self):
        self.gateways = fresh_gateways()
        self.router = StaticRuleRouter(self.gateways)

    def test_upi_picks_highest_success_rate(self):
        # GW_A has the best configured rate (0.95).
        self.assertEqual(self.router.choose(Payment("p", "UPI", 500)), "GW_A")

    def test_cards_large_amount_skips_out_of_range_gateway(self):
        # GW_A is above its maximum amount, so GW_B (0.90) beats GW_E (0.88)
        # and GW_C (0.85).
        self.assertEqual(self.router.choose(Payment("p", "Cards", 150000)), "GW_B")

    def test_net_banking_picks_highest_success_rate(self):
        self.assertEqual(self.router.choose(Payment("p", "Net Banking", 500)), "GW_A")

    def test_ties_break_by_fee_then_gateway_order(self):
        # Same success rate: the lower fee wins.
        pricey = Gateway("PRICEY", "Pricey", 0.9, 100, 2.0, ["UPI"], 1, 1000)
        cheap = Gateway("CHEAP", "Cheap", 0.9, 100, 1.0, ["UPI"], 1, 1000)
        router = StaticRuleRouter([pricey, cheap])
        self.assertEqual(router.choose(Payment("p", "UPI", 500)), "CHEAP")

        # Same success rate and fee: gateway order wins.
        first = Gateway("FIRST", "First", 0.9, 100, 1.0, ["UPI"], 1, 1000)
        second = Gateway("SECOND", "Second", 0.9, 100, 1.0, ["UPI"], 1, 1000)
        router = StaticRuleRouter([first, second])
        self.assertEqual(router.choose(Payment("p", "UPI", 500)), "FIRST")

    def test_does_not_learn_from_results(self):
        first_choice = self.router.choose(Payment("p", "UPI", 500))
        for _ in range(100):
            self.router.record_result(
                {
                    "gateway_id": first_choice,
                    "status": "FAILED",
                    "failure_reason": "GATEWAY_ERROR",
                }
            )
        self.assertEqual(self.router.choose(Payment("p", "UPI", 500)), first_choice)


if __name__ == "__main__":
    unittest.main()
