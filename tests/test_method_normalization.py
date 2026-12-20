"""Tests that results report the canonical payment method name."""

import unittest
from datetime import datetime

from app.gateways.failure_reasons import INELIGIBLE
from app.gateways.gateway import Gateway
from app.gateways.payment_status import FAILED, PENDING, SUCCESS
from app.gateways.simulator import GatewaySimulator
from app.simulation.clock import SimulatedClock
from config.gateway_config import GATEWAYS_BY_ID


class MethodNormalizationTests(unittest.TestCase):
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

    def test_results_use_canonical_method_names(self):
        simulator = GatewaySimulator(self.gateway, self.clock, seed=1)
        self.assertEqual(
            simulator.process_payment("upi", 500)["payment_method"], "UPI"
        )
        self.assertEqual(
            simulator.process_payment(" UPI ", 500)["payment_method"], "UPI"
        )

    def test_pending_upi_keeps_canonical_name_before_and_after_resolution(self):
        simulator = GatewaySimulator(
            self.gateway,
            self.clock,
            pending_probability=1.0,
            pending_delay_seconds=30,
            seed=1,
            insufficient_funds_probability=0,
            wrong_upi_pin_probability=0,
        )

        # Pending result entered as lowercase "upi".
        pending = simulator.process_payment("upi", 500)
        self.assertEqual(pending["status"], PENDING)
        self.assertEqual(pending["payment_method"], "UPI")

        # Resolved through check_payment_status.
        self.clock.advance(seconds=30)
        resolved = simulator.check_payment_status(pending["transaction_id"])
        self.assertIn(resolved["status"], (SUCCESS, FAILED))
        self.assertEqual(resolved["payment_method"], "UPI")

        # Resolved through resolve_due_payments.
        second = simulator.process_payment("upi", 500)
        self.assertEqual(second["payment_method"], "UPI")
        self.clock.advance(seconds=30)
        bulk = simulator.resolve_due_payments()
        self.assertEqual(len(bulk), 1)
        self.assertEqual(bulk[0]["transaction_id"], second["transaction_id"])
        self.assertEqual(bulk[0]["payment_method"], "UPI")

    def test_ineligible_result_reports_canonical_name(self):
        simulator = GatewaySimulator(self.gateway, self.clock, seed=1)
        # "cards" is a supported method, but 5 is below GW_A's minimum of 10.
        result = simulator.process_payment("cards", 5)
        self.assertEqual(result["status"], FAILED)
        self.assertEqual(result["failure_reason"], INELIGIBLE)
        self.assertEqual(result["payment_method"], "Cards")


if __name__ == "__main__":
    unittest.main()
