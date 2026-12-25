"""Tests for the standalone CUSUM change detector."""

import json
import unittest
from dataclasses import FrozenInstanceError

from app.routing.cusum_detector import Alarm, CusumDetector
from config.context_config import GATEWAY_IDS
from config.cusum_config import CUSUM_DRIFT, CUSUM_THRESHOLD


class CusumDetectorTests(unittest.TestCase):
    """CUSUM state, alarms, reset and validation."""

    def test_defaults_and_initial_state_are_zero(self):
        detector = CusumDetector()
        self.assertEqual(detector.drift, CUSUM_DRIFT)
        self.assertEqual(detector.threshold, CUSUM_THRESHOLD)
        for gateway_id in GATEWAY_IDS:
            self.assertEqual(
                detector.get_state(gateway_id),
                {"down": 0.0, "up": 0.0, "down_run": 0, "up_run": 0},
            )

    def test_get_state_returns_a_copy(self):
        detector = CusumDetector(drift=0.1, threshold=1.0)
        detector.update("GW_A", 0.8, 1)
        expected = {
            "down": 0.0,
            "up": 0.09999999999999995,
            "down_run": 0,
            "up_run": 1,
        }
        state = detector.get_state("GW_A")
        state["up"] = 99.0
        state["up_run"] = 99
        self.assertEqual(detector.get_state("GW_A"), expected)

    def test_two_failures_trigger_down_alarm_and_reset(self):
        detector = CusumDetector(drift=0.1, threshold=1.0)

        self.assertIsNone(detector.update("GW_A", 0.8, 0))
        state = detector.get_state("GW_A")
        self.assertAlmostEqual(state["down"], 0.7)
        self.assertEqual(state["up"], 0.0)
        self.assertEqual(state["down_run"], 1)
        self.assertEqual(state["up_run"], 0)

        alarm = detector.update("GW_A", 0.8, 0)
        self.assertIsInstance(alarm, Alarm)
        self.assertEqual(alarm.gateway_id, "GW_A")
        self.assertEqual(alarm.direction, "down")
        self.assertAlmostEqual(alarm.statistic, 1.4)
        self.assertEqual(alarm.run_length, 2)
        self.assertEqual(
            detector.get_state("GW_A"),
            {"down": 0.0, "up": 0.0, "down_run": 0, "up_run": 0},
        )

    def test_successes_alarm_up_on_the_eleventh(self):
        detector = CusumDetector(drift=0.1, threshold=1.0)

        for _ in range(9):
            self.assertIsNone(detector.update("GW_A", 0.8, 1))
        state = detector.get_state("GW_A")
        self.assertAlmostEqual(state["up"], 0.9)
        self.assertEqual(state["up_run"], 9)
        self.assertEqual(state["down"], 0.0)
        self.assertEqual(state["down_run"], 0)

        # The tenth success reaches the threshold; alarms are strict.
        self.assertIsNone(detector.update("GW_A", 0.8, 1))
        state = detector.get_state("GW_A")
        self.assertAlmostEqual(state["up"], 1.0)
        self.assertEqual(state["up_run"], 10)

        alarm = detector.update("GW_A", 0.8, 1)
        self.assertIsInstance(alarm, Alarm)
        self.assertEqual(alarm.gateway_id, "GW_A")
        self.assertEqual(alarm.direction, "up")
        self.assertAlmostEqual(alarm.statistic, 1.1)
        self.assertEqual(alarm.run_length, 11)
        self.assertEqual(
            detector.get_state("GW_A"),
            {"down": 0.0, "up": 0.0, "down_run": 0, "up_run": 0},
        )

    def test_run_counters_reset_when_statistics_return_to_zero(self):
        detector = CusumDetector(drift=0.1, threshold=100.0)

        # GW_A: one failure, then enough successes to drive down back to zero.
        for outcome in (0, 1, 1, 1):
            detector.update("GW_A", 0.8, outcome)
        state = detector.get_state("GW_A")
        self.assertEqual(state["down"], 0.0)
        self.assertEqual(state["down_run"], 0)
        self.assertAlmostEqual(state["up"], 0.3)
        self.assertEqual(state["up_run"], 3)

        # GW_B: one success, then one failure returns up to zero.
        detector.update("GW_B", 0.8, 1)
        detector.update("GW_B", 0.8, 0)
        state = detector.get_state("GW_B")
        self.assertEqual(state["up"], 0.0)
        self.assertEqual(state["up_run"], 0)
        self.assertAlmostEqual(state["down"], 0.7)
        self.assertEqual(state["down_run"], 1)

    def test_gateways_stay_independent_and_alarm_resets_only_that_gateway(self):
        detector = CusumDetector(drift=0.1, threshold=1.0)
        detector.update("GW_B", 0.8, 1)
        gw_b_before = detector.get_state("GW_B")

        detector.update("GW_A", 0.8, 0)
        alarm = detector.update("GW_A", 0.8, 0)

        self.assertEqual(alarm.gateway_id, "GW_A")
        self.assertEqual(
            detector.get_state("GW_A"),
            {"down": 0.0, "up": 0.0, "down_run": 0, "up_run": 0},
        )
        self.assertEqual(detector.get_state("GW_B"), gw_b_before)

    def test_reset_only_clears_the_named_gateway(self):
        detector = CusumDetector(drift=0.1, threshold=100.0)
        detector.update("GW_A", 0.8, 0)
        detector.update("GW_B", 0.8, 1)
        gw_b_before = detector.get_state("GW_B")

        detector.reset("GW_A")

        self.assertEqual(
            detector.get_state("GW_A"),
            {"down": 0.0, "up": 0.0, "down_run": 0, "up_run": 0},
        )
        self.assertEqual(detector.get_state("GW_B"), gw_b_before)

    def test_alarm_is_frozen_and_to_dict_is_json_safe(self):
        alarm = Alarm("GW_A", "up", 1.23456789, 3)
        self.assertEqual(
            alarm.to_dict(),
            {
                "gateway_id": "GW_A",
                "direction": "up",
                "statistic": 1.234568,
                "run_length": 3,
            },
        )
        json.dumps(alarm.to_dict())
        with self.assertRaises(FrozenInstanceError):
            alarm.direction = "down"

    def test_invalid_gateway_ids_raise(self):
        detector = CusumDetector()
        with self.assertRaises(ValueError):
            detector.update("GW_UNKNOWN", 0.5, 1)
        with self.assertRaises(ValueError):
            detector.get_state("GW_UNKNOWN")
        with self.assertRaises(ValueError):
            detector.reset("GW_UNKNOWN")

    def test_invalid_p_expected_and_outcome_leave_state_unchanged(self):
        detector = CusumDetector(drift=0.1, threshold=100.0)
        detector.update("GW_A", 0.8, 1)
        before = detector.get_state("GW_A")

        bad_expected = (
            -0.01,
            1.01,
            2,
            "0.5",
            None,
            True,
            float("nan"),
            float("inf"),
            float("-inf"),
        )
        for value in bad_expected:
            with self.assertRaises(ValueError):
                detector.update("GW_A", value, 1)
            self.assertEqual(detector.get_state("GW_A"), before)

        bad_outcomes = (-1, 2, 0.5, 0.0, 1.0, "1", None, True, False)
        for outcome in bad_outcomes:
            with self.assertRaises(ValueError):
                detector.update("GW_A", 0.8, outcome)
            self.assertEqual(detector.get_state("GW_A"), before)

    def test_invalid_constructor_values_raise(self):
        for bad_drift in (
            -0.01,
            float("nan"),
            float("inf"),
            float("-inf"),
            "0.1",
            None,
            True,
        ):
            with self.assertRaises(ValueError):
                CusumDetector(drift=bad_drift)

        for bad_threshold in (
            0,
            -1,
            float("nan"),
            float("inf"),
            float("-inf"),
            "1",
            None,
            True,
        ):
            with self.assertRaises(ValueError):
                CusumDetector(threshold=bad_threshold)

        # Boundary values that are valid.
        self.assertEqual(CusumDetector(drift=0, threshold=0.01).drift, 0.0)


if __name__ == "__main__":
    unittest.main()
