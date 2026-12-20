"""Tests for runtime gateway performance tracking."""

import unittest

from app.gateways.failure_reasons import GATEWAY_ERROR, TIMEOUT
from app.gateways.gateway import Gateway
from app.gateways.performance import GatewayPerformance
from config.gateway_config import GATEWAYS_BY_ID


class GatewayPerformanceTests(unittest.TestCase):
    """GW_A starts with success_rate 0.95 and latency 500 ms."""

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
        self.performance = GatewayPerformance(self.gateway)

    def test_degrade_lowers_rate_and_raises_latency(self):
        self.performance.degrade(success_rate_drop=0.10, latency_increase=200)
        self.assertAlmostEqual(self.performance.get_success_rate(), 0.85)
        self.assertAlmostEqual(self.performance.get_current_latency(), 700)

    def test_recover_raises_rate_and_lowers_latency(self):
        self.performance.degrade(success_rate_drop=0.20, latency_increase=300)
        self.performance.recover(success_rate_gain=0.05, latency_decrease=100)
        self.assertAlmostEqual(self.performance.get_success_rate(), 0.80)
        self.assertAlmostEqual(self.performance.get_current_latency(), 700)

    def test_degrade_clamps_success_rate_at_zero(self):
        self.performance.degrade(success_rate_drop=2.0)
        self.assertEqual(self.performance.get_success_rate(), 0.0)

    def test_recover_clamps_success_rate_at_one(self):
        self.performance.recover(success_rate_gain=1.0)
        self.assertEqual(self.performance.get_success_rate(), 1.0)

    def test_recover_clamps_latency_at_zero(self):
        self.performance.recover(latency_decrease=9999)
        self.assertEqual(self.performance.get_current_latency(), 0.0)

    def test_per_method_degrade_leaves_other_methods_alone(self):
        self.performance.degrade(success_rate_drop=0.30, payment_method="Cards")
        self.assertAlmostEqual(self.performance.get_success_rate("Cards"), 0.65)
        self.assertAlmostEqual(self.performance.get_success_rate("UPI"), 0.95)
        self.assertAlmostEqual(self.performance.get_success_rate(), 0.95)

    def test_per_method_rate_uses_normalized_names(self):
        self.performance.update_success_rate(0.5, payment_method="cards")
        self.assertEqual(self.performance.get_success_rate("Cards"), 0.5)
        self.assertEqual(self.performance.get_success_rate(" CARDS "), 0.5)

    def test_outage_set_and_clear(self):
        self.assertFalse(self.performance.is_in_outage())
        self.assertIsNone(self.performance.outage_mode)

        self.performance.set_outage()
        self.assertTrue(self.performance.is_in_outage())
        self.assertEqual(self.performance.outage_mode, GATEWAY_ERROR)

        self.performance.set_outage(TIMEOUT)
        self.assertEqual(self.performance.outage_mode, TIMEOUT)

        self.performance.clear_outage()
        self.assertFalse(self.performance.is_in_outage())
        self.assertIsNone(self.performance.outage_mode)

    def test_reset_restores_everything(self):
        self.performance.degrade(
            success_rate_drop=0.30, latency_increase=200, payment_method="Cards"
        )
        self.performance.set_outage(TIMEOUT)

        self.performance.reset()

        self.assertAlmostEqual(
            self.performance.get_success_rate(), self.gateway.success_rate
        )
        self.assertAlmostEqual(
            self.performance.get_success_rate("Cards"), self.gateway.success_rate
        )
        self.assertEqual(
            self.performance.get_current_latency(), self.gateway.average_latency
        )
        self.assertFalse(self.performance.is_in_outage())
        self.assertIsNone(self.performance.outage_mode)

    def test_invalid_success_rate_raises(self):
        with self.assertRaises(ValueError):
            self.performance.update_success_rate(1.5)
        with self.assertRaises(ValueError):
            self.performance.update_success_rate(-0.1)
        with self.assertRaises(TypeError):
            self.performance.update_success_rate("high")

    def test_invalid_latency_raises(self):
        with self.assertRaises(ValueError):
            self.performance.update_average_latency(-1)
        with self.assertRaises(TypeError):
            self.performance.update_average_latency("fast")

    def test_invalid_degrade_and_recover_values_raise(self):
        with self.assertRaises(ValueError):
            self.performance.degrade(success_rate_drop=-0.1)
        with self.assertRaises(ValueError):
            self.performance.degrade(latency_increase=-1)
        with self.assertRaises(ValueError):
            self.performance.recover(success_rate_gain=-0.1)
        with self.assertRaises(ValueError):
            self.performance.recover(latency_decrease=-1)

    def test_invalid_outage_mode_raises(self):
        with self.assertRaises(ValueError):
            self.performance.set_outage("BOGUS")

    def test_existing_methods_still_work(self):
        snapshot = self.performance.get_current_performance()
        self.assertEqual(snapshot["gateway_id"], self.gateway.gateway_id)
        self.assertAlmostEqual(
            snapshot["current_success_rate"], self.gateway.success_rate
        )
        self.assertAlmostEqual(
            snapshot["current_average_latency"], self.gateway.average_latency
        )

        self.assertEqual(self.performance.update_success_rate(0.5), 0.5)
        self.assertEqual(self.performance.update_average_latency(123), 123.0)
        self.assertEqual(self.performance.get_current_latency(), 123.0)


if __name__ == "__main__":
    unittest.main()
