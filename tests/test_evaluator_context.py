"""Tests that records and routers see the payment context (bank, hour)."""

import unittest
from datetime import datetime

from app.evaluation.evaluator import run_evaluation
from app.evaluation.payments import generate_payments
from app.routing.base import Router
from app.routing.payment import Payment
from app.routing.registry import BASELINE_ROUTERS
from app.simulation.clock import SimulatedClock
from app.simulation.context import simulated_hour
from config.context_config import BANKS


class HourSpyRouter(Router):
    """Test router that records the hour it sees for each payment."""

    name = "hour_spy"

    def __init__(self, gateways):
        super().__init__(gateways)
        self.seen_hours = []

    def choose(self, payment):
        self.seen_hours.append(payment.hour)
        return super().choose(payment)

    def select(self, payment, candidates):
        return candidates[0].gateway_id


class EvaluatorContextTests(unittest.TestCase):
    """The evaluator stamps bank and hour on every record."""

    def test_records_have_bank_and_hour(self):
        payments = generate_payments(100, seed=42, with_banks=True)
        result = run_evaluation(BASELINE_ROUTERS["random"], payments, seed=42)

        for record in result["records"]:
            self.assertIn(record["bank"], BANKS)
            self.assertGreaterEqual(record["hour"], 0)
            self.assertLessEqual(record["hour"], 23)

    def test_unroutable_payment_still_gets_bank_and_hour(self):
        payments = [Payment("p1", "Net Banking", 5, bank="HDFC")]
        result = run_evaluation(BASELINE_ROUTERS["static_rules"], payments, seed=42)

        record = result["records"][0]
        self.assertIsNone(record["gateway_id"])
        self.assertEqual(record["bank"], "HDFC")
        self.assertEqual(record["hour"], 0)

    def test_router_hour_matches_clock_at_send_time(self):
        payments = generate_payments(60, seed=42, with_banks=True)
        created = []

        def factory(gateways, router_seed):
            router = HourSpyRouter(gateways)
            created.append(router)
            return router

        tick_seconds = 2.0
        result = run_evaluation(factory, payments, seed=42, tick_seconds=tick_seconds)

        # Recompute the hour independently from a fresh clock.
        clock = SimulatedClock(datetime(2025, 1, 1, 9, 0))
        expected_hours = []
        for index in range(len(payments)):
            if index > 0:
                clock.advance(seconds=tick_seconds)
            expected_hours.append(simulated_hour(clock))

        self.assertEqual(
            [record["hour"] for record in result["records"]], expected_hours
        )
        self.assertEqual(created[0].seen_hours, expected_hours)


if __name__ == "__main__":
    unittest.main()
