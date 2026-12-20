"""Tests that the simulator reads live performance from GatewayPerformance."""

import unittest
from datetime import datetime

from app.gateways.failure_reasons import GATEWAY, GATEWAY_ERROR
from app.gateways.gateway import Gateway
from app.gateways.payment_status import FAILED, PENDING, SUCCESS
from app.gateways.performance import GatewayPerformance
from app.gateways.simulator import GatewaySimulator
from app.simulation.clock import SimulatedClock
from config.gateway_config import GATEWAYS_BY_ID


class SimulatorPerformanceTests(unittest.TestCase):
    """The simulator must use runtime performance, not the original config."""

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
        self.performance = GatewayPerformance(self.gateway)
        self.simulator = GatewaySimulator(
            self.gateway,
            self.clock,
            performance=self.performance,
            latency_spike_probability=0,
            timeout_threshold_ms=100000,
            insufficient_funds_probability=0,
            wrong_upi_pin_probability=0,
            seed=1,
        )

    def test_latency_is_reported_and_positive(self):
        result = self.simulator.process_payment("UPI", 500)
        self.assertIsNotNone(result["latency_ms"])
        self.assertGreater(result["latency_ms"], 0)

    def test_fee_is_reported_on_success(self):
        self.performance.update_success_rate(1.0)
        result = self.simulator.process_payment("UPI", 500)
        self.assertEqual(result["status"], SUCCESS)
        self.assertEqual(result["transaction_fee"], self.gateway.transaction_fee)

    def test_fee_is_zero_on_failure(self):
        self.performance.update_success_rate(0.0)
        result = self.simulator.process_payment("UPI", 500)
        self.assertEqual(result["status"], FAILED)
        self.assertEqual(result["transaction_fee"], 0.0)

    def test_degraded_gateway_fails_more(self):
        # With rate 1.0 every payment succeeds...
        self.performance.update_success_rate(1.0)
        successes = sum(
            self.simulator.process_payment("Cards", 500)["status"] == SUCCESS
            for _ in range(20)
        )
        self.assertEqual(successes, 20)

        # ...and with rate 0.0 every payment fails.
        self.performance.update_success_rate(0.0)
        failures = sum(
            self.simulator.process_payment("Cards", 500)["status"] == FAILED
            for _ in range(20)
        )
        self.assertEqual(failures, 20)

    def test_per_method_degradation_only_affects_that_method(self):
        self.performance.update_success_rate(1.0)
        self.performance.update_success_rate(0.0, payment_method="Cards")

        self.assertEqual(self.simulator.process_payment("Cards", 500)["status"], FAILED)
        self.assertEqual(self.simulator.process_payment("UPI", 500)["status"], SUCCESS)

    def test_gateway_error_outage_fails_everything(self):
        self.performance.update_success_rate(1.0)
        self.performance.set_outage()

        result = self.simulator.process_payment("UPI", 500)
        self.assertEqual(result["status"], FAILED)
        self.assertEqual(result["failure_reason"], GATEWAY_ERROR)
        self.assertEqual(result["failure_category"], GATEWAY)

    def test_pending_fee_is_zero_until_resolved(self):
        simulator = GatewaySimulator(
            self.gateway,
            self.clock,
            pending_probability=1.0,
            pending_delay_seconds=30,
            performance=self.performance,
            latency_spike_probability=0,
            timeout_threshold_ms=100000,
            insufficient_funds_probability=0,
            wrong_upi_pin_probability=0,
            seed=1,
        )
        self.performance.update_success_rate(1.0)

        result = simulator.process_payment("UPI", 500)
        self.assertEqual(result["status"], PENDING)
        self.assertEqual(result["transaction_fee"], 0.0)

        self.clock.advance(seconds=30)
        resolved = simulator.check_payment_status(result["transaction_id"])
        self.assertEqual(resolved["status"], SUCCESS)
        self.assertEqual(resolved["transaction_fee"], self.gateway.transaction_fee)


if __name__ == "__main__":
    unittest.main()
