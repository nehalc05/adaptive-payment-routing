"""Tests for the time-based performance schedule."""

import unittest
from datetime import datetime, timedelta

from app.gateways.failure_reasons import GATEWAY_ERROR
from app.gateways.gateway import Gateway
from app.gateways.payment_status import FAILED, SUCCESS
from app.gateways.performance import GatewayPerformance
from app.gateways.simulator import GatewaySimulator
from app.simulation.clock import SimulatedClock
from app.simulation.schedule import PerformanceSchedule
from config.gateway_config import GATEWAYS_BY_ID


class PerformanceScheduleTests(unittest.TestCase):
    """Events take effect exactly when the simulated clock reaches them."""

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
        self.schedule = PerformanceSchedule(
            self.clock, {self.gateway.gateway_id: self.performance}
        )

    def _at(self, seconds):
        """Return the clock start plus a number of seconds."""
        return self.clock.start_time + timedelta(seconds=seconds)

    def test_events_do_nothing_before_their_time(self):
        self.schedule.add_event(60, "GW_A", "degrade", success_rate_drop=0.2)
        applied = self.schedule.apply_due(self._at(59))
        self.assertEqual(applied, [])
        self.assertAlmostEqual(self.performance.get_success_rate(), 0.95)

    def test_events_apply_once_in_time_order(self):
        self.schedule.add_event(30, "GW_A", "set_success_rate", new_success_rate=0.5)
        self.schedule.add_event(10, "GW_A", "set_success_rate", new_success_rate=0.7)

        applied = self.schedule.apply_due(self._at(30))
        self.assertEqual([event["at_seconds"] for event in applied], [10, 30])
        self.assertEqual(self.performance.get_success_rate(), 0.5)

        # Nothing is applied a second time.
        self.assertEqual(self.schedule.apply_due(self._at(40)), [])

    def test_reset_replays_events(self):
        self.schedule.add_event(10, "GW_A", "degrade", success_rate_drop=0.2)
        self.schedule.apply_due(self._at(10))
        self.assertAlmostEqual(self.performance.get_success_rate(), 0.75)

        # Reset both the performance and the schedule, then replay.
        self.performance.reset()
        self.schedule.reset()
        applied = self.schedule.apply_due(self._at(10))
        self.assertEqual(len(applied), 1)
        self.assertAlmostEqual(self.performance.get_success_rate(), 0.75)

    def test_gradual_degradation_adds_up_to_total(self):
        events = self.schedule.add_gradual_degradation(
            "GW_A",
            0,
            40,
            steps=5,
            total_success_drop=0.5,
            total_latency_increase=100,
        )
        self.assertEqual(len(events), 5)

        self.schedule.apply_due(self._at(40))
        self.assertAlmostEqual(self.performance.get_success_rate(), 0.45)
        self.assertAlmostEqual(self.performance.get_current_latency(), 600)

    def test_payment_after_event_sees_new_rate(self):
        self.performance.update_success_rate(1.0)
        self.schedule.add_event(10, "GW_A", "set_success_rate", new_success_rate=0.0)

        simulator = GatewaySimulator(
            self.gateway,
            self.clock,
            performance=self.performance,
            schedule=self.schedule,
            seed=1,
            latency_spike_probability=0,
            timeout_threshold_ms=100000,
            insufficient_funds_probability=0,
            wrong_upi_pin_probability=0,
        )

        # Before the event: rate 1.0, so the payment succeeds.
        self.assertEqual(simulator.process_payment("Cards", 500)["status"], SUCCESS)

        # The event fires at t=10 and the rate becomes 0.0.
        self.clock.advance(seconds=10)
        self.assertEqual(simulator.process_payment("Cards", 500)["status"], FAILED)

    def test_outage_start_and_end(self):
        self.schedule.add_event(10, "GW_A", "start_outage")
        self.schedule.add_event(20, "GW_A", "end_outage")

        self.schedule.apply_due(self._at(9))
        self.assertFalse(self.performance.is_in_outage())

        self.schedule.apply_due(self._at(10))
        self.assertTrue(self.performance.is_in_outage())
        self.assertEqual(self.performance.outage_mode, GATEWAY_ERROR)

        self.schedule.apply_due(self._at(20))
        self.assertFalse(self.performance.is_in_outage())


if __name__ == "__main__":
    unittest.main()
