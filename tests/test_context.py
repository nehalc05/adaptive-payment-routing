"""Tests for the simulation context helpers and effects."""

import unittest
from datetime import datetime

from app.simulation.clock import SimulatedClock
from app.simulation.context import (
    DEFAULT_CONTEXT_EFFECTS,
    ContextEffects,
    amount_band,
    hour_bucket,
    simulated_hour,
)
from config.context_config import BANK_WEIGHTS


class TimeAndBandTests(unittest.TestCase):
    """Hours and amount bands switch exactly at their boundaries."""

    def test_hour_bucket_boundaries(self):
        expected = {
            0: "night",
            5: "night",
            6: "morning",
            11: "morning",
            12: "afternoon",
            17: "afternoon",
            18: "evening",
            23: "evening",
        }
        for hour, bucket in expected.items():
            self.assertEqual(hour_bucket(hour), bucket)

    def test_hour_out_of_range_raises(self):
        with self.assertRaises(ValueError):
            hour_bucket(24)
        with self.assertRaises(ValueError):
            hour_bucket(-1)

    def test_amount_band_edges(self):
        self.assertEqual(amount_band(499), "small")
        self.assertEqual(amount_band(500), "medium")
        self.assertEqual(amount_band(4999), "medium")
        self.assertEqual(amount_band(5000), "large")

    def test_simulated_hour(self):
        clock = SimulatedClock(datetime(2025, 1, 1, 9, 0))
        self.assertEqual(simulated_hour(clock), 0)

        clock.advance(seconds=25)  # one simulated hour
        self.assertEqual(simulated_hour(clock), 1)

        clock.advance(seconds=275)  # t=300 -> hour 12
        self.assertEqual(simulated_hour(clock), 12)

        clock.advance(seconds=299)  # t=599 -> last hour
        self.assertEqual(simulated_hour(clock), 23)

        clock.advance(seconds=1)  # t=600 -> a new simulated day
        self.assertEqual(simulated_hour(clock), 0)

        clock.advance(seconds=25)  # t=625 -> hour 1
        self.assertEqual(simulated_hour(clock), 1)


class ContextEffectsTests(unittest.TestCase):
    """The multiplier is the product of all matching rules."""

    def test_single_rule(self):
        effects = ContextEffects(
            [{"gateway_id": "GW_A", "bank": "HDFC", "multiplier": 0.82}]
        )
        self.assertAlmostEqual(effects.multiplier("GW_A", "HDFC", 10, 100), 0.82)

    def test_stacked_rules(self):
        effects = ContextEffects(
            [
                {"gateway_id": "GW_A", "bank": "HDFC", "multiplier": 0.82},
                {"gateway_id": "GW_A", "hour_bucket": "evening", "multiplier": 0.90},
            ]
        )
        self.assertAlmostEqual(
            effects.multiplier("GW_A", "HDFC", 20, 100), 0.82 * 0.90
        )

    def test_no_matching_rule_is_one(self):
        self.assertEqual(
            DEFAULT_CONTEXT_EFFECTS.multiplier("GW_B", "HDFC", 10, 100), 1.0
        )

    def test_bank_none_skips_bank_rules(self):
        # Only the evening rule matches when the bank is unknown.
        self.assertAlmostEqual(
            DEFAULT_CONTEXT_EFFECTS.multiplier("GW_A", None, 20, 100), 0.90
        )
        self.assertAlmostEqual(
            DEFAULT_CONTEXT_EFFECTS.multiplier("GW_A", "HDFC", 20, 100), 0.82 * 0.90
        )

    def test_invalid_rules_raise(self):
        bad_rules = [
            [{"gateway_id": "GW_X", "bank": "HDFC", "multiplier": 0.8}],
            [{"gateway_id": "GW_A", "bank": "UNKNOWN", "multiplier": 0.8}],
            [{"gateway_id": "GW_A", "hour_bucket": "lunch", "multiplier": 0.8}],
            [{"gateway_id": "GW_A", "amount_band": "huge", "multiplier": 0.8}],
            [{"gateway_id": "GW_A", "bank": "HDFC", "multiplier": 0}],
            [{"gateway_id": "GW_A", "bank": "HDFC", "multiplier": -1}],
            [
                {
                    "gateway_id": "GW_A",
                    "bank": "HDFC",
                    "hour_bucket": "evening",
                    "multiplier": 0.8,
                }
            ],
            [{"gateway_id": "GW_A", "multiplier": 0.8}],
            [{"gateway_id": "GW_A", "bank": "HDFC", "multiplier": "low"}],
        ]
        for rules in bad_rules:
            with self.assertRaises(ValueError):
                ContextEffects(rules)

    def test_bank_weights_sum_to_one(self):
        self.assertAlmostEqual(sum(BANK_WEIGHTS.values()), 1.0)


if __name__ == "__main__":
    unittest.main()
