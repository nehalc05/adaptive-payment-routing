"""Tests that every payment result has the same keys."""

import unittest
from datetime import datetime

from app.gateways.gateway import Gateway
from app.gateways.payment_status import FAILED, PENDING, SUCCESS
from app.gateways.simulator import GatewaySimulator
from app.simulation.clock import SimulatedClock
from config.gateway_config import GATEWAYS_BY_ID


EXPECTED_KEYS = {
    "status",
    "gateway_id",
    "amount",
    "payment_method",
    "failure_reason",
    "failure_category",
    "transaction_id",
    "resolves_at",
    "latency_ms",
    "transaction_fee",
}


class ResultShapeTests(unittest.TestCase):
    """All result types must expose exactly the same keys."""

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

    def assert_shape(self, result):
        self.assertEqual(set(result), EXPECTED_KEYS)

    def test_ineligible_result_shape(self):
        simulator = GatewaySimulator(self.gateway, self.clock, seed=1)
        self.assert_shape(simulator.process_payment("wallet", 500))

    def test_immediate_success_result_shape(self):
        gateway = Gateway("TEST_OK", "Always OK", 1.0, 100, 1.0, ["UPI"], 10, 1000)
        # Guaranteed outcome: no latency spike and a timeout threshold far above
        # any sampled latency.
        simulator = GatewaySimulator(
            gateway, self.clock, seed=1,
            latency_spike_probability=0, timeout_threshold_ms=100000,
            insufficient_funds_probability=0, wrong_upi_pin_probability=0,
        )
        result = simulator.process_payment("UPI", 100)
        self.assertEqual(result["status"], SUCCESS)
        self.assert_shape(result)

    def test_immediate_failure_result_shape(self):
        gateway = Gateway("TEST_FAIL", "Always Fail", 0.0, 100, 1.0, ["UPI"], 10, 1000)
        # Guaranteed outcome: no latency spike and a timeout threshold far above
        # any sampled latency.
        simulator = GatewaySimulator(
            gateway, self.clock, seed=1,
            latency_spike_probability=0, timeout_threshold_ms=100000,
            insufficient_funds_probability=0, wrong_upi_pin_probability=0,
        )
        result = simulator.process_payment("UPI", 100)
        self.assertEqual(result["status"], FAILED)
        self.assert_shape(result)

    def test_pending_result_shape(self):
        simulator = GatewaySimulator(
            self.gateway,
            self.clock,
            pending_probability=1.0,
            pending_delay_seconds=30,
            seed=1,
            insufficient_funds_probability=0,
            wrong_upi_pin_probability=0,
        )
        result = simulator.process_payment("UPI", 500)
        self.assertEqual(result["status"], PENDING)
        self.assert_shape(result)

    def test_resolved_result_shape(self):
        simulator = GatewaySimulator(
            self.gateway,
            self.clock,
            pending_probability=1.0,
            pending_delay_seconds=30,
            seed=1,
            insufficient_funds_probability=0,
            wrong_upi_pin_probability=0,
        )
        result = simulator.process_payment("UPI", 500)
        self.clock.advance(seconds=30)

        resolved = simulator.resolve_due_payments()
        self.assertEqual(len(resolved), 1)
        self.assert_shape(resolved[0])

        # check_payment_status returns the same shape after resolution.
        self.assert_shape(simulator.check_payment_status(result["transaction_id"]))


if __name__ == "__main__":
    unittest.main()
