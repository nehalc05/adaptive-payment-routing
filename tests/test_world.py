"""Tests for fresh worlds, seed derivation and full reset."""

import unittest

from app.gateways.payment_status import PENDING
from app.simulation.seeds import derive_seed
from app.simulation.world import build_world


class WorldTests(unittest.TestCase):
    """Worlds are isolated, reproducible and fully resettable."""

    PAYMENTS = [("UPI", 500), ("Cards", 300), ("UPI", 800)]

    def _run_payments(self, world):
        """Run the same payment list through every simulator of a world."""
        results = []
        for simulator in world.simulators:
            for payment_method, amount in self.PAYMENTS:
                results.append(simulator.process_payment(payment_method, amount))
            results.extend(world.advance(seconds=60))
        return results

    def test_same_seed_worlds_behave_identically_and_independently(self):
        world_a = build_world(seed=42)
        world_b = build_world(seed=42)

        self.assertEqual(self._run_payments(world_a), self._run_payments(world_b))

        # The objects are separate: changing one world leaves the other alone.
        world_a.performances["GW_A"].degrade(success_rate_drop=0.5)
        self.assertNotEqual(
            world_a.performances["GW_A"].get_success_rate(),
            world_b.performances["GW_A"].get_success_rate(),
        )

    def test_gateways_in_one_world_do_not_share_a_random_sequence(self):
        world = build_world(seed=42)
        latencies = [
            simulator.process_payment("Cards", 500)["latency_ms"]
            for simulator in world.simulators
        ]
        self.assertGreater(len(set(latencies)), 1)

    def test_derive_seed_is_stable_and_name_dependent(self):
        self.assertEqual(derive_seed(42, "GW_A"), derive_seed(42, "GW_A"))
        self.assertNotEqual(derive_seed(42, "GW_A"), derive_seed(42, "GW_B"))

    def test_reset_reproduces_results_and_clears_state(self):
        world = build_world(seed=42, pending_probability=1.0)
        simulator = world.simulators[0]
        performance = world.performances["GW_A"]

        first = [simulator.process_payment("UPI", 500) for _ in range(3)]
        self.assertTrue(any(result["status"] == PENDING for result in first))

        # Leave an outage and an applied schedule event behind.
        performance.set_outage()
        world.schedule.add_event(5, "GW_A", "set_success_rate", new_success_rate=0.0)
        world.advance(seconds=5)
        self.assertEqual(performance.get_success_rate("UPI"), 0.0)

        world.reset()

        # State is cleared and time is back at the start.
        self.assertFalse(performance.is_in_outage())
        self.assertEqual(simulator.resolve_due_payments(), [])
        self.assertEqual(world.clock.now(), world.clock.start_time)
        self.assertAlmostEqual(performance.get_success_rate("UPI"), 0.95)

        # The same payments produce exactly the same results again.
        second = [simulator.process_payment("UPI", 500) for _ in range(3)]
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
