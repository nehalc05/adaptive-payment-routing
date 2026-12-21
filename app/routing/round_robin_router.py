"""Round-robin baseline router: spreads payments across gateways in order."""

from app.routing.base import Router


class RoundRobinRouter(Router):
    """Picks the next eligible gateway in a repeating cycle.

    It walks the full gateway list in order, skipping gateways that cannot
    handle the payment, and remembers where it stopped.
    """

    name = "round_robin"

    def __init__(self, gateways):
        """Store the gateways and start before the first one."""
        super().__init__(gateways)
        # Index of the gateway chosen last; -1 means "not started yet".
        self._last_index = -1

    def select(self, payment, candidates):
        """Return the next candidate after the last chosen index."""
        candidate_ids = {gateway.gateway_id for gateway in candidates}
        gateway_count = len(self.gateways)

        # Walk the FULL list once, starting just after the last choice.
        for offset in range(1, gateway_count + 1):
            index = (self._last_index + offset) % gateway_count
            gateway = self.gateways[index]
            if gateway.gateway_id in candidate_ids:
                self._last_index = index
                return gateway.gateway_id

        # choose() already made sure candidates is not empty.
        return None
