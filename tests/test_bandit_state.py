"""Tests for per-gateway discounted bandit evidence."""

import unittest

from app.routing.bandit_state import BanditState
from config.bandit_config import DISCOUNT
from config.context_config import GATEWAY_IDS


class BanditStateTests(unittest.TestCase):
    """BanditState starts empty, updates one gateway and resets cleanly."""

    def test_default_discount_and_initial_state_are_zero(self):
        state = BanditState()
        self.assertEqual(state.discount, DISCOUNT)
        for gateway_id in GATEWAY_IDS:
            self.assertEqual(state.evidence(gateway_id), (0.0, 0.0, 0.0))
            for value in state.evidence(gateway_id):
                self.assertIsInstance(value, float)

    def test_evidence_returns_immutable_tuple(self):
        state = BanditState()
        evidence = state.evidence("GW_A")
        self.assertIsInstance(evidence, tuple)
        with self.assertRaises(TypeError):
            evidence[0] = 1.0

    def test_hand_computed_discounted_sequence(self):
        state = BanditState(discount=0.9)
        state.update("GW_A", 1, 0.8)
        self.assertEqual(state.evidence("GW_A"), (1.0, 0.8, 1.0))

        state.update("GW_A", 0, 0.4)
        # S = 0.9 * 1 + 0 = 0.9, M = 0.9 * 0.8 + 0.4 = 1.12, N = 0.9 * 1 + 1 = 1.9
        self.assertAlmostEqual(state.evidence("GW_A")[0], 0.9)
        self.assertAlmostEqual(state.evidence("GW_A")[1], 1.12)
        self.assertAlmostEqual(state.evidence("GW_A")[2], 1.9)

    def test_discount_one_gives_plain_sums(self):
        state = BanditState(discount=1.0)
        state.update("GW_B", 1, 0.7)
        state.update("GW_B", 0, 0.3)
        state.update("GW_B", 1, 0.5)
        self.assertEqual(state.evidence("GW_B"), (2.0, 1.5, 3.0))

    def test_only_the_updated_gateway_changes(self):
        state = BanditState(discount=0.95)
        before = {gateway_id: state.evidence(gateway_id) for gateway_id in GATEWAY_IDS}
        state.update("GW_C", 1, 0.85)

        for gateway_id in GATEWAY_IDS:
            if gateway_id == "GW_C":
                self.assertEqual(state.evidence(gateway_id), (1.0, 0.85, 1.0))
            else:
                self.assertEqual(state.evidence(gateway_id), before[gateway_id])

    def test_invalid_inputs_raise_value_error(self):
        state = BanditState()

        with self.assertRaises(ValueError):
            state.evidence("GW_UNKNOWN")
        with self.assertRaises(ValueError):
            state.update("GW_UNKNOWN", 1, 0.5)
        with self.assertRaises(ValueError):
            state.reset("GW_UNKNOWN")
        for bad_outcome in (-1, 2, 0.5, "1", None, True):
            with self.assertRaises(ValueError):
                state.update("GW_A", bad_outcome, 0.5)
        for bad_expected in (-0.01, 1.01, 2, "0.5", None, True):
            with self.assertRaises(ValueError):
                state.update("GW_A", 1, bad_expected)
        for bad_discount in (0, -0.1, 1.01, "0.9", None, True):
            with self.assertRaises(ValueError):
                BanditState(discount=bad_discount)

    def test_reset_only_clears_the_named_gateway(self):
        state = BanditState(discount=0.9)
        state.update("GW_A", 1, 0.8)
        state.update("GW_B", 0, 0.4)

        state.reset("GW_A")

        self.assertEqual(state.evidence("GW_A"), (0.0, 0.0, 0.0))
        self.assertEqual(state.evidence("GW_B"), (0.0, 0.4, 1.0))

    def test_instances_are_independent(self):
        first = BanditState(discount=0.9)
        second = BanditState(discount=0.9)

        first.update("GW_A", 1, 0.8)
        self.assertEqual(second.evidence("GW_A"), (0.0, 0.0, 0.0))

        second.update("GW_B", 0, 0.2)
        self.assertEqual(first.evidence("GW_A"), (1.0, 0.8, 1.0))
        self.assertEqual(first.evidence("GW_B"), (0.0, 0.0, 0.0))
        self.assertEqual(second.evidence("GW_A"), (0.0, 0.0, 0.0))
        self.assertEqual(second.evidence("GW_B"), (0.0, 0.2, 1.0))


if __name__ == "__main__":
    unittest.main()
