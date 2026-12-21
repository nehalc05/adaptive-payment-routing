"""Tests for the round-robin baseline router."""

import unittest

from app.routing.payment import Payment
from app.routing.round_robin_router import RoundRobinRouter
from config.gateway_config import GATEWAY_SPECS, make_gateway


def fresh_gateways():
    """Build new Gateway objects from the configured specs."""
    return [make_gateway(spec) for spec in GATEWAY_SPECS]


class RoundRobinRouterTests(unittest.TestCase):
    """The rotation follows gateway order and skips ineligible gateways."""

    def setUp(self):
        self.gateways = fresh_gateways()

    def _choices(self, router, method, amount, count):
        """Choose `count` times for the same method and amount."""
        return [
            router.choose(Payment(f"pay_{i}", method, amount))
            for i in range(count)
        ]

    def test_upi_rotation(self):
        router = RoundRobinRouter(self.gateways)
        self.assertEqual(
            self._choices(router, "UPI", 500, 8),
            ["GW_A", "GW_B", "GW_D", "GW_E"] * 2,
        )

    def test_net_banking_rotation(self):
        router = RoundRobinRouter(self.gateways)
        self.assertEqual(
            self._choices(router, "Net Banking", 500, 6),
            ["GW_A", "GW_C", "GW_D", "GW_A", "GW_C", "GW_D"],
        )

    def test_rotation_continues_from_last_chosen_gateway(self):
        router = RoundRobinRouter(self.gateways)

        # UPI: GW_A, GW_B, GW_D - the last index is 3.
        self.assertEqual(
            self._choices(router, "UPI", 500, 3),
            ["GW_A", "GW_B", "GW_D"],
        )

        # Cards 150000: candidates are GW_B, GW_C, GW_E.
        # Starting after index 3 gives GW_E.
        self.assertEqual(router.choose(Payment("p", "Cards", 150000)), "GW_E")

        # UPI again wraps around from after GW_E to GW_A.
        self.assertEqual(router.choose(Payment("p", "UPI", 500)), "GW_A")

    def test_unroutable_payment_does_not_move_rotation(self):
        router = RoundRobinRouter(self.gateways)

        self.assertEqual(router.choose(Payment("p", "UPI", 500)), "GW_A")

        # Nobody accepts Net Banking below 10 INR.
        self.assertIsNone(router.choose(Payment("p", "Net Banking", 5)))

        # The rotation continues after GW_A, not after the failed payment.
        self.assertEqual(router.choose(Payment("p", "UPI", 500)), "GW_B")

    def test_two_fresh_routers_give_identical_sequences(self):
        first = RoundRobinRouter(self.gateways)
        second = RoundRobinRouter(self.gateways)
        payments = [Payment(f"p{i}", "UPI", 500) for i in range(10)]

        self.assertEqual(
            [first.choose(payment) for payment in payments],
            [second.choose(payment) for payment in payments],
        )

    def test_record_result_does_not_change_behaviour(self):
        plain = RoundRobinRouter(self.gateways)
        with_results = RoundRobinRouter(self.gateways)
        payments = [Payment(f"p{i}", "UPI", 500) for i in range(6)]

        plain_choices = []
        recorded_choices = []
        for payment in payments:
            plain_choices.append(plain.choose(payment))
            chosen = with_results.choose(payment)
            recorded_choices.append(chosen)
            with_results.record_result({"gateway_id": chosen, "status": "FAILED"})

        self.assertEqual(plain_choices, recorded_choices)


if __name__ == "__main__":
    unittest.main()
