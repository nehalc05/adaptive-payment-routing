"""Tests for context effects in the simulator."""

import unittest

from app.gateways.failure_reasons import (
    CUSTOMER,
    GATEWAY_ERROR,
    INELIGIBLE,
    INSUFFICIENT_FUNDS,
)
from app.gateways.payment_status import FAILED, SUCCESS
from app.simulation.context import DEFAULT_CONTEXT_EFFECTS, ContextEffects
from app.simulation.world import build_world
from config.gateway_config import GATEWAYS_BY_ID


def quiet_gw_a(world):
    """Return the GW_A simulator with noise sources switched off."""
    simulator = next(
        simulator
        for simulator in world.simulators
        if simulator.gateway.gateway_id == "GW_A"
    )
    simulator.insufficient_funds_probability = 0.0
    simulator.wrong_upi_pin_probability = 0.0
    simulator.pending_probability = 0.0
    simulator.latency_spike_probability = 0.0
    simulator.timeout_threshold_ms = 100000
    return simulator


class ContextSimulatorTests(unittest.TestCase):
    """Effects change only the probability, never the random draws."""

    def test_no_effects_is_backward_compatible(self):
        world_plain = build_world(seed=42, context_effects=None)
        world_explicit = build_world(seed=42, context_effects=None)

        plain_results = [
            simulator.process_payment("UPI", 500)
            for simulator in world_plain.simulators
            for _ in range(60)
        ]
        explicit_results = [
            simulator.process_payment("UPI", 500, bank="HDFC")
            for simulator in world_explicit.simulators
            for _ in range(60)
        ]

        self.assertEqual(plain_results, explicit_results)
        for plain, explicit in zip(world_plain.simulators, world_explicit.simulators):
            self.assertEqual(plain._rng.getstate(), explicit._rng.getstate())

    def test_context_effects_do_not_consume_extra_draws(self):
        world_plain = build_world(seed=42, context_effects=None)
        world_effects = build_world(seed=42, context_effects=DEFAULT_CONTEXT_EFFECTS)

        for plain, effects in zip(world_plain.simulators, world_effects.simulators):
            plain.process_payment("UPI", 500)
            effects.process_payment("UPI", 500, bank="HDFC")
            self.assertEqual(plain._rng.getstate(), effects._rng.getstate())

    def _successes(self, bank, count=4000, seed=42):
        world = build_world(seed=seed, context_effects=DEFAULT_CONTEXT_EFFECTS)
        simulator = quiet_gw_a(world)
        return sum(
            simulator.process_payment("UPI", 500, bank=bank)["status"] == SUCCESS
            for _ in range(count)
        )

    def test_hdfc_succeeds_less_than_sbi(self):
        hdfc_successes = self._successes("HDFC")
        sbi_successes = self._successes("SBI")

        self.assertLess(hdfc_successes, sbi_successes)
        # GW_A is 0.82x for HDFC, so the ratio should be near 0.82.
        self.assertAlmostEqual(hdfc_successes / sbi_successes, 0.82, delta=0.05)

    def test_evening_effect_on_gw_a(self):
        world = build_world(seed=42, context_effects=DEFAULT_CONTEXT_EFFECTS)
        simulator = quiet_gw_a(world)
        world.performances["GW_A"].update_success_rate(1.0)

        # Morning (hour 8): no rule applies for SBI.
        world.clock.advance(seconds=200)
        morning = sum(
            simulator.process_payment("UPI", 500, bank="SBI")["status"] == SUCCESS
            for _ in range(2000)
        )

        # Evening (hour 20): GW_A gets a 0.90 multiplier.
        world.clock.advance(seconds=300)
        evening = sum(
            simulator.process_payment("UPI", 500, bank="SBI")["status"] == SUCCESS
            for _ in range(2000)
        )

        self.assertEqual(morning, 2000)
        self.assertAlmostEqual(evening / 2000, 0.90, delta=0.03)

    def test_bank_none_applies_no_bank_rule(self):
        world = build_world(seed=42, context_effects=DEFAULT_CONTEXT_EFFECTS)
        simulator = quiet_gw_a(world)
        world.performances["GW_A"].update_success_rate(1.0)

        successes = sum(
            simulator.process_payment("UPI", 500, bank=None)["status"] == SUCCESS
            for _ in range(1000)
        )
        self.assertEqual(successes, 1000)

    def test_eligibility_fees_and_categories_are_unchanged(self):
        world = build_world(seed=42, context_effects=DEFAULT_CONTEXT_EFFECTS)
        simulator = quiet_gw_a(world)

        # Eligibility is unchanged by context.
        ineligible = simulator.process_payment("wallet", 500)
        self.assertEqual(ineligible["status"], FAILED)
        self.assertEqual(ineligible["failure_reason"], INELIGIBLE)
        self.assertEqual(ineligible["transaction_fee"], 0.0)

        # The fee is charged only on success.
        world.performances["GW_A"].update_success_rate(1.0)
        success = simulator.process_payment("UPI", 500, bank="SBI")
        self.assertEqual(success["status"], SUCCESS)
        self.assertEqual(
            success["transaction_fee"], GATEWAYS_BY_ID["GW_A"].transaction_fee
        )

        world.performances["GW_A"].update_success_rate(0.0)
        failure = simulator.process_payment("UPI", 500, bank="SBI")
        self.assertEqual(failure["status"], FAILED)
        self.assertEqual(failure["failure_reason"], GATEWAY_ERROR)
        self.assertEqual(failure["transaction_fee"], 0.0)

        simulator.insufficient_funds_probability = 1.0
        customer = simulator.process_payment("UPI", 500, bank="SBI")
        self.assertEqual(customer["failure_reason"], INSUFFICIENT_FUNDS)
        self.assertEqual(customer["failure_category"], CUSTOMER)

    def test_probability_stays_within_bounds(self):
        # A multiplier far above 1 behaves like a probability of 1.
        high_effects = ContextEffects(
            [{"gateway_id": "GW_A", "bank": "HDFC", "multiplier": 10.0}]
        )
        world = build_world(seed=42, context_effects=high_effects)
        simulator = quiet_gw_a(world)
        statuses = [
            simulator.process_payment("UPI", 500, bank="HDFC")["status"]
            for _ in range(200)
        ]
        self.assertTrue(all(status == SUCCESS for status in statuses))

        # A multiplier near 0 behaves like a probability of 0 (never negative).
        low_effects = ContextEffects(
            [{"gateway_id": "GW_A", "bank": "HDFC", "multiplier": 1e-9}]
        )
        world = build_world(seed=7, context_effects=low_effects)
        simulator = quiet_gw_a(world)
        successes = sum(
            simulator.process_payment("UPI", 500, bank="HDFC")["status"] == SUCCESS
            for _ in range(200)
        )
        self.assertLess(successes, 5)


if __name__ == "__main__":
    unittest.main()
