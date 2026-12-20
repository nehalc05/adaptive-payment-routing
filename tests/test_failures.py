"""Tests for customer failures, timeouts and unknown outcomes."""

import random
import unittest
from datetime import datetime

from app.gateways.failure_reasons import (
    CUSTOMER,
    GATEWAY,
    GATEWAY_ERROR,
    INELIGIBLE,
    INSUFFICIENT_FUNDS,
    TIMEOUT,
    UNKNOWN_OUTCOME,
    WRONG_UPI_PIN,
)
from app.gateways.gateway import Gateway
from app.gateways.payment_status import FAILED, SUCCESS, UNKNOWN
from app.gateways.performance import GatewayPerformance
from app.gateways.simulator import GatewaySimulator
from app.simulation.clock import SimulatedClock
from config.gateway_config import GATEWAYS_BY_ID


class CountingRandom(random.Random):
    """A Random that counts how many .random() draws were taken."""

    def __init__(self, seed):
        super().__init__(seed)
        self.random_calls = 0

    def random(self):
        self.random_calls += 1
        return super().random()


class FailureTests(unittest.TestCase):
    """Each failure type can be forced and carries the right reason/category."""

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

    def _simulator(self, performance=None, **kwargs):
        """Build a simulator with settings that keep each test focused."""
        settings = {
            "clock": self.clock,
            "performance": performance,
            "latency_spike_probability": 0,
            "timeout_threshold_ms": 100000,
            "insufficient_funds_probability": 0.0,
            "wrong_upi_pin_probability": 0.0,
            "seed": 1,
        }
        settings.update(kwargs)
        return GatewaySimulator(self.gateway, **settings)

    def test_insufficient_funds(self):
        simulator = self._simulator(insufficient_funds_probability=1.0)
        result = simulator.process_payment("UPI", 500)
        self.assertEqual(result["status"], FAILED)
        self.assertEqual(result["failure_reason"], INSUFFICIENT_FUNDS)
        self.assertEqual(result["failure_category"], CUSTOMER)

    def test_wrong_upi_pin(self):
        simulator = self._simulator(wrong_upi_pin_probability=1.0)
        result = simulator.process_payment("UPI", 500)
        self.assertEqual(result["status"], FAILED)
        self.assertEqual(result["failure_reason"], WRONG_UPI_PIN)
        self.assertEqual(result["failure_category"], CUSTOMER)

    def test_wrong_upi_pin_never_on_non_upi(self):
        simulator = self._simulator(wrong_upi_pin_probability=1.0)
        result = simulator.process_payment("Cards", 500)
        self.assertNotEqual(result["failure_reason"], WRONG_UPI_PIN)

    def test_gateway_error(self):
        performance = GatewayPerformance(self.gateway)
        performance.update_success_rate(0.0)
        simulator = self._simulator(performance=performance)
        result = simulator.process_payment("UPI", 500)
        self.assertEqual(result["status"], FAILED)
        self.assertEqual(result["failure_reason"], GATEWAY_ERROR)
        self.assertEqual(result["failure_category"], GATEWAY)

    def test_ineligible(self):
        simulator = self._simulator()
        result = simulator.process_payment("wallet", 500)
        self.assertEqual(result["status"], FAILED)
        self.assertEqual(result["failure_reason"], INELIGIBLE)
        self.assertEqual(result["failure_category"], INELIGIBLE)

    def test_timeout_returns_unknown_then_resolves(self):
        # A very slow gateway makes every sampled latency exceed the threshold.
        performance = GatewayPerformance(self.gateway)
        performance.update_average_latency(5000)
        simulator = self._simulator(performance=performance, timeout_threshold_ms=2000)

        result = simulator.process_payment("UPI", 500)
        self.assertEqual(result["status"], UNKNOWN)
        self.assertEqual(result["failure_reason"], TIMEOUT)
        self.assertEqual(result["failure_category"], UNKNOWN_OUTCOME)
        self.assertIsNotNone(result["transaction_id"])
        self.assertIsNotNone(result["resolves_at"])
        self.assertNotIn("_final_status", result)

        # After the verification delay the hidden outcome becomes visible.
        self.clock.advance(seconds=60)
        resolved = simulator.check_payment_status(result["transaction_id"])
        self.assertIn(resolved["status"], (SUCCESS, FAILED))

    def test_timeout_outage_resolves_to_failed(self):
        performance = GatewayPerformance(self.gateway)
        performance.set_outage(TIMEOUT)
        simulator = self._simulator(performance=performance)

        result = simulator.process_payment("UPI", 500)
        self.assertEqual(result["status"], UNKNOWN)
        self.assertEqual(result["failure_reason"], TIMEOUT)

        self.clock.advance(seconds=60)
        resolved = simulator.check_payment_status(result["transaction_id"])
        self.assertEqual(resolved["status"], FAILED)

    def test_duplicate_resolution_is_prevented(self):
        performance = GatewayPerformance(self.gateway)
        performance.update_average_latency(5000)
        simulator = self._simulator(performance=performance, timeout_threshold_ms=2000)

        result = simulator.process_payment("UPI", 500)
        self.clock.advance(seconds=60)

        first = simulator.resolve_due_payments()
        self.assertEqual(len(first), 1)
        self.assertEqual(simulator.resolve_due_payments(), [])

        # The status check keeps returning the same final result.
        again = simulator.check_payment_status(result["transaction_id"])
        self.assertEqual(again, first[0])

    def test_customer_failure_wins_over_timeout(self):
        performance = GatewayPerformance(self.gateway)
        performance.update_average_latency(5000)  # every latency > threshold
        simulator = self._simulator(
            performance=performance,
            insufficient_funds_probability=1.0,
            timeout_threshold_ms=2000,
        )

        result = simulator.process_payment("UPI", 500)
        self.assertEqual(result["status"], FAILED)
        self.assertEqual(result["failure_reason"], INSUFFICIENT_FUNDS)
        self.assertEqual(result["failure_category"], CUSTOMER)
        self.assertIsNone(result["transaction_id"])

    def test_customer_failure_wins_over_gateway_error_outage(self):
        performance = GatewayPerformance(self.gateway)
        performance.set_outage(GATEWAY_ERROR)
        simulator = self._simulator(
            performance=performance,
            insufficient_funds_probability=1.0,
        )

        result = simulator.process_payment("UPI", 500)
        self.assertEqual(result["status"], FAILED)
        self.assertEqual(result["failure_reason"], INSUFFICIENT_FUNDS)
        self.assertEqual(result["failure_category"], CUSTOMER)

    def test_customer_failure_wins_over_timeout_outage(self):
        performance = GatewayPerformance(self.gateway)
        performance.set_outage(TIMEOUT)
        simulator = self._simulator(
            performance=performance,
            insufficient_funds_probability=1.0,
        )

        result = simulator.process_payment("UPI", 500)
        self.assertEqual(result["status"], FAILED)
        self.assertEqual(result["failure_reason"], INSUFFICIENT_FUNDS)
        self.assertEqual(result["failure_category"], CUSTOMER)

    def test_customer_failures_never_end_as_success(self):
        simulator = self._simulator(
            insufficient_funds_probability=0.5,
            wrong_upi_pin_probability=0.5,
            pending_probability=1.0,
        )

        customer_failures = 0
        for _ in range(500):
            result = simulator.process_payment("UPI", 500)
            if result["failure_category"] == CUSTOMER:
                customer_failures += 1
                self.assertEqual(result["status"], FAILED)
                # A customer failure is final: nothing is stored to resolve later.
                self.assertIsNone(result["transaction_id"])

        self.assertGreater(customer_failures, 0)

        # Everything that was stored resolves to a gateway outcome, never a
        # customer failure, so a customer failure can never become SUCCESS.
        self.clock.advance(seconds=120)
        for resolved in simulator.resolve_due_payments():
            self.assertNotEqual(resolved["failure_category"], CUSTOMER)

    def test_eligible_payment_consumes_six_draws(self):
        simulator = self._simulator()
        counting_rng = CountingRandom(1)
        simulator._rng = counting_rng

        simulator.process_payment("UPI", 500)
        self.assertEqual(counting_rng.random_calls, 6)

    def test_ineligible_payment_consumes_no_draws(self):
        simulator = self._simulator()
        counting_rng = CountingRandom(1)
        simulator._rng = counting_rng

        simulator.process_payment("wallet", 500)
        self.assertEqual(counting_rng.random_calls, 0)


if __name__ == "__main__":
    unittest.main()
