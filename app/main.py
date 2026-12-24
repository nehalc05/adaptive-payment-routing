"""Simulator demo (NOT a router).

This script shows how the simulated world behaves over time: gateways share
one simulated clock, GW_B has an outage, and GW_A gradually degrades for
Cards payments. It only measures outcomes; no routing logic is involved.
"""

from app.gateways.payment_status import SUCCESS
from app.simulation.world import build_world

PAYMENTS_PER_GATEWAY = 20
AMOUNT = 500


def run_window(world):
    """Send Cards payments to each gateway and count successes."""
    successes = {}
    for gateway, simulator in zip(world.gateways, world.simulators):
        wins = 0
        for _ in range(PAYMENTS_PER_GATEWAY):
            if simulator.process_payment("Cards", AMOUNT)["status"] == SUCCESS:
                wins += 1
        successes[gateway.gateway_id] = wins
    return successes


def main():
    """Run the three time windows and print a success table."""
    # Context effects are off so the demo stays focused on outages and degradation.
    world = build_world(seed=42, context_effects=None)

    # Schedule, in seconds from the clock start:
    # - GW_B is down from t=60 to t=180.
    # - GW_A degrades on Cards gradually between t=60 and t=180.
    world.schedule.add_event(60, "GW_B", "start_outage")
    world.schedule.add_event(180, "GW_B", "end_outage")
    world.schedule.add_gradual_degradation(
        "GW_A",
        60,
        180,
        steps=6,
        total_success_drop=0.6,
        total_latency_increase=300,
        payment_method="Cards",
    )

    gateway_ids = [gateway.gateway_id for gateway in world.gateways]

    # Each checkpoint stands for a window: before, during and after the events.
    checkpoints = [
        ("before", 30),   # nothing has happened yet
        ("during", 150),  # outage active, GW_A partly degraded
        ("after", 220),   # outage over, GW_A fully degraded
    ]

    print(f"Simulator demo - Cards payments, {PAYMENTS_PER_GATEWAY} per gateway")
    print("(this is NOT a router)\n")
    print(f"{'window':<8}" + "".join(f"{gateway_id:>10}" for gateway_id in gateway_ids))

    elapsed = 0
    for name, at_seconds in checkpoints:
        world.advance(seconds=at_seconds - elapsed)
        elapsed = at_seconds
        successes = run_window(world)
        row = "".join(f"{successes[gateway_id]:>10}" for gateway_id in gateway_ids)
        print(f"{name:<8}{row}")

    print(f"\nValues are successes out of {PAYMENTS_PER_GATEWAY}.")
    print("GW_B should drop during the outage and recover after it.")
    print("GW_A should drop for Cards as the gradual degradation applies.")
    print("GW_D does not support Cards, so it always shows 0 (ineligible).")


if __name__ == "__main__":
    main()
