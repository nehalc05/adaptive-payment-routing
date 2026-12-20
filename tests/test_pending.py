"""Tests for pending payment resolution."""

import unittest
from datetime import datetime

from app.gateways.gateway import Gateway
from app.gateways.payment_status import FAILED, PENDING, SUCCESS
from app.gateways.simulator import GatewaySimulator
from app.simulation.clock import SimulatedClock
from config.gateway_config import GATEWAYS_BY_ID


class PendingPaymentTests(unittest.TestCase):
    """Pending payments resolve once the simulated clock passes the delay."""

    def setUp(self):
        base = GATEWAYS_BY_ID["GW_A"]
        self.gateway = Gateway(
            base.gateway_id,
            base.gateway_name,
            base.success_rate,
            base.average_latency,
            base.transaction_fee,
            list(base.supported_payment_methods),
            base.min_transaction_amount,
            base.max_transaction_amount,
        )
        self.clock = SimulatedClock(datetime(2025, 1, 1, 9, 0))
        self.simulator = GatewaySimulator(
            self.gateway,
            self.clock,
            pending_probability=1.0,
            pending_delay_seconds=30,
            seed=42,
            insufficient_funds_probability=0,
            wrong_upi_pin_probability=0,
        )

    def test_upi_payment_is_pending(self):
        result = self.simulator.process_payment("UPI", 500)
        self.assertEqual(result["status"], PENDING)
        self.assertIsNotNone(result["transaction_id"])
        self.assertIsNotNone(result["resolves_at"])

    def test_pending_payment_resolves_after_delay(self):
        result = self.simulator.process_payment("UPI", 500)
        transaction_id = result["transaction_id"]

        # Before the delay has passed, the payment is still pending.
        before = self.simulator.check_payment_status(transaction_id)
        self.assertEqual(before["status"], PENDING)

        # Advance the simulated clock by the full delay.
        self.clock.advance(seconds=30)

        # The payment is resolved exactly once...
        resolved = self.simulator.resolve_due_payments()
        self.assertEqual(len(resolved), 1)
        self.assertEqual(resolved[0]["transaction_id"], transaction_id)

        # ...and is never returned again.
        self.assertEqual(self.simulator.resolve_due_payments(), [])

        # The status check now returns the final outcome.
        after = self.simulator.check_payment_status(transaction_id)
        self.assertIn(after["status"], (SUCCESS, FAILED))


if __name__ == "__main__":
    unittest.main()
