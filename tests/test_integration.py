"""Integration tests: gateways, clock, schedule and pending outcomes together."""

import unittest

from app.gateways.failure_reasons import GATEWAY_ERROR
from app.gateways.payment_status import FAILED, PENDING, SUCCESS, UNKNOWN
from app.simulation.world import build_world


class IntegrationTests(unittest.TestCase):
    """One world runs an outage, pending and UNKNOWN payments end to end."""

    def _run_scenario(self, seed):
        """Run the same scenario and return (all results, resolved results)."""
        # Context effects are off so the configured success rates (1.0 here)
        # stay the only thing deciding gateway outcomes in this test.
        world = build_world(
            seed=seed, pending_probability=1.0, context_effects=None
        )

        # This scenario is not about customer failures: disable them so the
        # timeout and pending paths are exercised reliably.
        for simulator in world.simulators:
            simulator.insufficient_funds_probability = 0.0
            simulator.wrong_upi_pin_probability = 0.0

        # GW_B always succeeds outside an outage, so the outage is visible.
        world.performances["GW_B"].update_success_rate(1.0)
        world.schedule.add_event(300, "GW_B", "start_outage")
        world.schedule.add_event(600, "GW_B", "end_outage")

        gw_a = world.simulators[0]
        gw_b = world.simulators[1]

        results = []
        resolved = []

        # Before the outage: GW_B succeeds.
        results.append(gw_b.process_payment("Cards", 500))

        # t=300: the outage starts.
        world.advance(seconds=300)
        results.append(gw_b.process_payment("Cards", 500))

        # A pending UPI payment resolves while time moves.
        results.append(gw_a.process_payment("UPI", 500))
        resolved.extend(world.advance(seconds=30))

        # A timed-out payment becomes UNKNOWN and resolves later.
        world.performances["GW_A"].update_average_latency(5000)
        results.append(gw_a.process_payment("UPI", 500))
        world.performances["GW_A"].update_average_latency(500)
        resolved.extend(world.advance(seconds=60))

        # Still during the outage: GW_B fails.
        results.append(gw_b.process_payment("Cards", 500))

        # t=600: the outage ends and GW_B succeeds again.
        world.advance(seconds=210)
        results.append(gw_b.process_payment("Cards", 500))

        return results, resolved

    def test_outage_payments_fail_and_recovery_payments_succeed(self):
        results, _ = self._run_scenario(42)
        gw_b_results = [r for r in results if r["gateway_id"] == "GW_B"]

        self.assertEqual(len(gw_b_results), 4)
        self.assertEqual(gw_b_results[0]["status"], SUCCESS)  # before
        self.assertEqual(gw_b_results[1]["status"], FAILED)   # during
        self.assertEqual(gw_b_results[1]["failure_reason"], GATEWAY_ERROR)
        self.assertEqual(gw_b_results[2]["status"], FAILED)   # still during
        self.assertEqual(gw_b_results[3]["status"], SUCCESS)  # after

    def test_pending_and_unknown_payments_resolve(self):
        results, resolved = self._run_scenario(42)
        statuses = [r["status"] for r in results]

        self.assertIn(PENDING, statuses)
        self.assertIn(UNKNOWN, statuses)
        # Two payments resolved: the pending one and the unknown one.
        self.assertEqual(len(resolved), 2)
        for result in resolved:
            self.assertIn(result["status"], (SUCCESS, FAILED))

    def test_nothing_resolves_twice(self):
        _, resolved = self._run_scenario(42)
        transaction_ids = [r["transaction_id"] for r in resolved]
        self.assertEqual(len(transaction_ids), len(set(transaction_ids)))

    def test_gateways_share_one_clock(self):
        world = build_world(seed=42)
        for simulator in world.simulators:
            self.assertIs(simulator.clock, world.clock)
        self.assertIs(world.schedule.clock, world.clock)

    def test_same_seed_gives_identical_results(self):
        # Full result lists, including transaction ids.
        self.assertEqual(self._run_scenario(42), self._run_scenario(42))

    def test_different_seed_gives_different_results(self):
        self.assertNotEqual(self._run_scenario(42), self._run_scenario(7))


if __name__ == "__main__":
    unittest.main()
