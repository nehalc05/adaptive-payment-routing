"""Baseline scenarios for the benchmark.

A scenario is a function scenario(world, total_seconds) that adds events to
world.schedule. Timings are fractions of total_seconds.
"""


def stable_scenario(world, total_seconds):
    """Do nothing: gateways keep behaving as configured."""
    return None


def disruption_scenario(world, total_seconds):
    """Introduce an outage, a degradation and a timeout outage over time."""

    def at(fraction):
        return total_seconds * fraction

    # GW_B is completely down between 20% and 40% of the run.
    world.schedule.add_event(at(0.20), "GW_B", "start_outage")
    world.schedule.add_event(at(0.40), "GW_B", "end_outage")

    # GW_A degrades on ALL methods between 40% and 60%. GW_A has the best
    # configured success rate, so a router that trusts the configuration
    # keeps sending payments to it while it gets worse.
    world.schedule.add_gradual_degradation(
        "GW_A",
        at(0.40),
        at(0.60),
        steps=6,
        total_success_drop=0.5,
        total_latency_increase=300,
    )

    # GW_E produces slow, unknown outcomes between 70% and 80%.
    world.schedule.add_event(at(0.70), "GW_E", "start_outage", mode="TIMEOUT")
    world.schedule.add_event(at(0.80), "GW_E", "end_outage")


SCENARIOS = {
    "stable": stable_scenario,
    "disruption": disruption_scenario,
}
