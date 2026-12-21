"""Random baseline router: picks any eligible gateway uniformly."""

import random

from app.routing.base import Router


class RandomRouter(Router):
    """Chooses a random eligible gateway.

    This is the floor every smarter router must beat.
    """

    name = "random"

    def __init__(self, gateways, seed):
        """Create the router with its own random generator."""
        super().__init__(gateways)
        # A private generator: never share it with a simulator.
        self._rng = random.Random(seed)

    def select(self, payment, candidates):
        """Pick one candidate at random."""
        return self._rng.choice(candidates).gateway_id
