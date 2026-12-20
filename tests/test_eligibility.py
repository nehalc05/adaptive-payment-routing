"""Tests for gateway eligibility checks and failure reasons."""

import unittest
from datetime import datetime

from app.gateways.failure_reasons import GATEWAY_ERROR, INELIGIBLE
from app.gateways.gateway import Gateway
from app.gateways.payment_status import FAILED, PENDING, SUCCESS
from app.gateways.simulator import GatewaySimulator
from app.simulation.clock import SimulatedClock
from config.gateway_config import GATEWAYS_BY_ID


class EligibilityTests(unittest.TestCase):
    """GW_A supports UPI, Cards and Net Banking for 10 to 100000."""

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
        self.simulator = GatewaySimulator(self.gateway, self.clock, seed=1)

    def test_rejects_unsupported_method(self):
        self.assertFalse(self.gateway.supports_transaction("wallet", 500))
        result = self.simulator.process_payment("wallet", 500)
        self.assertEqual(result["status"], FAILED)
        self.assertEqual(result["failure_reason"], INELIGIBLE)

    def test_rejects_amount_below_minimum(self):
        self.assertFalse(self.gateway.supports_transaction("UPI", 5))
        result = self.simulator.process_payment("UPI", 5)
        self.assertEqual(result["status"], FAILED)
        self.assertEqual(result["failure_reason"], INELIGIBLE)

    def test_rejects_amount_above_maximum(self):
        self.assertFalse(self.gateway.supports_transaction("UPI", 100001))
        result = self.simulator.process_payment("UPI", 100001)
        self.assertEqual(result["status"], FAILED)
        self.assertEqual(result["failure_reason"], INELIGIBLE)

    def test_eligible_payment_succeeds_when_success_rate_is_one(self):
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
        self.assertIsNone(result["failure_reason"])

    def test_eligible_payment_fails_when_success_rate_is_zero(self):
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
        self.assertEqual(result["failure_reason"], GATEWAY_ERROR)

    def test_payment_method_matching_is_case_insensitive(self):
        for method in ("upi", " UPI ", "Upi"):
            self.assertTrue(self.gateway.supports_transaction(method, 500))

    def test_simulator_treats_method_names_as_upi(self):
        simulator = GatewaySimulator(
            self.gateway,
            self.clock,
            pending_probability=1.0,
            pending_delay_seconds=30,
            seed=1,
            insufficient_funds_probability=0,
            wrong_upi_pin_probability=0,
        )
        for method in ("upi", " UPI ", "Upi"):
            result = simulator.process_payment(method, 500)
            self.assertEqual(result["status"], PENDING)


if __name__ == "__main__":
    unittest.main()
