"""Tests that seeded simulation runs are reproducible."""

import unittest
from datetime import datetime

from app.gateways.gateway import Gateway
from app.gateways.simulator import GatewaySimulator
from app.simulation.clock import SimulatedClock
from app.simulation.runner import run_payments
from config.gateway_config import GATEWAYS_BY_ID


# A mix of UPI and non-UPI payments so pending results are exercised.
PAYMENTS = [
    ("UPI", 500),
    ("UPI", 750),
    ("Cards", 300),
    ("UPI", 1200),
    ("Net Banking", 100),
]

TICK_SECONDS = 10


class DeterminismTests(unittest.TestCase):
    """Same seed must produce identical output; a different seed must not."""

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

    def _run(self, seed):
        """Run the payment list with a fresh clock and simulator for a seed."""
        clock = SimulatedClock(datetime(2025, 1, 1, 9, 0))
        simulator = GatewaySimulator(
            self.gateway,
            clock,
            pending_probability=1.0,
            pending_delay_seconds=30,
            seed=seed,
        )
        return run_payments(simulator, PAYMENTS, TICK_SECONDS, clock)

    def test_same_seed_produces_identical_output(self):
        first_run = self._run(42)
        second_run = self._run(42)
        # Includes transaction IDs and the order payments resolve in.
        self.assertEqual(first_run, second_run)

    def test_different_seed_produces_different_output(self):
        first_run = self._run(42)
        third_run = self._run(7)
        self.assertNotEqual(first_run, third_run)


if __name__ == "__main__":
    unittest.main()
