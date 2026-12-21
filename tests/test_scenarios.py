"""Tests for the baseline scenarios."""

import unittest

from app.evaluation.scenarios import disruption_scenario, stable_scenario
from app.gateways.failure_reasons import TIMEOUT
from app.simulation.world import build_world


class ScenarioTests(unittest.TestCase):
    """Scenarios change gateway performance only at their planned times."""

    def test_disruption_phases(self):
        world = build_world(seed=42)
        disruption_scenario(world, 1000)

        # Nothing has happened yet at t=199.
        world.advance(seconds=199)
        self.assertFalse(world.performances["GW_B"].is_in_outage())
        gw_a_rate_before = world.performances["GW_A"].get_success_rate()
        gw_a_latency_before = world.performances["GW_A"].get_current_latency()

        # GW_B outage runs from 200 s to 400 s.
        world.advance(seconds=1)  # t=200
        self.assertTrue(world.performances["GW_B"].is_in_outage())
        world.advance(seconds=199)  # t=399
        self.assertTrue(world.performances["GW_B"].is_in_outage())
        world.advance(seconds=1)  # t=400
        self.assertFalse(world.performances["GW_B"].is_in_outage())

        # GW_A is about 0.5 less successful and 300 ms slower at t=600.
        world.advance(seconds=200)  # t=600
        self.assertAlmostEqual(
            gw_a_rate_before - world.performances["GW_A"].get_success_rate(),
            0.5,
            places=5,
        )
        self.assertAlmostEqual(
            world.performances["GW_A"].get_current_latency() - gw_a_latency_before,
            300,
            places=5,
        )

        # GW_E TIMEOUT outage runs from 700 s to 800 s.
        world.advance(seconds=99)  # t=699
        self.assertFalse(world.performances["GW_E"].is_in_outage())
        world.advance(seconds=1)  # t=700
        self.assertTrue(world.performances["GW_E"].is_in_outage())
        self.assertEqual(world.performances["GW_E"].outage_mode, TIMEOUT)
        world.advance(seconds=99)  # t=799
        self.assertTrue(world.performances["GW_E"].is_in_outage())
        world.advance(seconds=1)  # t=800
        self.assertFalse(world.performances["GW_E"].is_in_outage())

    def test_stable_scenario_changes_nothing(self):
        world = build_world(seed=42)
        before = [performance.get_current_performance() for performance in world.performances.values()]

        stable_scenario(world, 1000)
        world.advance(seconds=1000)

        after = [performance.get_current_performance() for performance in world.performances.values()]
        self.assertEqual(before, after)

    def test_two_worlds_with_same_scenario_end_identical(self):
        world_a = build_world(seed=42)
        world_b = build_world(seed=42)
        disruption_scenario(world_a, 1000)
        disruption_scenario(world_b, 1000)

        world_a.advance(seconds=1000)
        world_b.advance(seconds=1000)

        for gateway_id in world_a.performances:
            self.assertEqual(
                world_a.performances[gateway_id].get_current_performance(),
                world_b.performances[gateway_id].get_current_performance(),
            )


if __name__ == "__main__":
    unittest.main()
