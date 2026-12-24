"""A complete simulated world: clock, gateways, simulators and schedule."""

from datetime import datetime

from app.gateways.performance import GatewayPerformance
from app.gateways.simulator import GatewaySimulator
from app.simulation.clock import SimulatedClock
from app.simulation.context import DEFAULT_CONTEXT_EFFECTS
from app.simulation.schedule import PerformanceSchedule
from app.simulation.seeds import derive_seed
from config.gateway_config import (
    GATEWAY_SPECS,
    PENDING_DELAY_SECONDS,
    PENDING_PROBABILITY,
    make_gateway,
)
from config.simulation_config import SEED


class World:
    """One self-contained simulation run.

    A world owns its own clock, gateways, performances, simulators and
    schedule, so two worlds never share state.
    """

    def __init__(self, clock, gateways, performances, simulators, schedule):
        self.clock = clock
        self.gateways = gateways
        self.performances = performances
        self.simulators = simulators
        self.schedule = schedule

    def advance(self, seconds=0, minutes=0, hours=0):
        """Move time forward and resolve everything that becomes due.

        Advances the clock, applies due schedule events and resolves due
        payments on every simulator. Returns the list of resolved results.
        """
        self.clock.advance(seconds=seconds, minutes=minutes, hours=hours)
        self.schedule.apply_due(self.clock.now())

        resolved = []
        for simulator in self.simulators:
            resolved.extend(simulator.resolve_due_payments())
        return resolved

    def reset(self):
        """Reset the clock, performances, simulators and schedule."""
        self.clock.reset()
        for performance in self.performances.values():
            performance.reset()
        for simulator in self.simulators:
            simulator.reset()
        self.schedule.reset()


def build_world(
    seed=SEED,
    pending_probability=PENDING_PROBABILITY,
    pending_delay_seconds=PENDING_DELAY_SECONDS,
    start_time=None,
    context_effects=DEFAULT_CONTEXT_EFFECTS,
):
    """Create an entirely new world from GATEWAY_SPECS.

    Context effects are enabled by default; pass context_effects=None to
    disable them. The same seed always produces the same behaviour, and
    separate worlds never share objects.
    """
    if start_time is None:
        start_time = datetime(2025, 1, 1, 9, 0)
    if not isinstance(start_time, datetime):
        raise TypeError("start_time must be a datetime object.")

    clock = SimulatedClock(start_time)
    gateways = [make_gateway(spec) for spec in GATEWAY_SPECS]
    performances = {
        gateway.gateway_id: GatewayPerformance(gateway) for gateway in gateways
    }
    schedule = PerformanceSchedule(clock, performances)
    simulators = [
        GatewaySimulator(
            gateway,
            clock,
            pending_probability,
            pending_delay_seconds,
            seed=derive_seed(seed, gateway.gateway_id),
            performance=performances[gateway.gateway_id],
            schedule=schedule,
            context_effects=context_effects,
        )
        for gateway in gateways
    ]
    return World(clock, gateways, performances, simulators, schedule)
