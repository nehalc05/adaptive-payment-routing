"""Base class for all routing strategies.

A payment flows through a router like this:

    Payment -> choose() -> eligible gateways -> select() -> gateway_id

The router only SELECTS a gateway; it never sends the payment. The benchmark
sends the payment to the chosen gateway's simulator and passes the result
back. Routers see only Gateway objects and payment results - never
simulators, live performance, outages or the schedule.
"""


class Router:
    """Base class for all routing strategies."""

    name = "router"

    def __init__(self, gateways):
        """Store the gateways in their original order."""
        # Copy the list so callers keep ownership of theirs.
        self.gateways = list(gateways)

        gateway_ids = [gateway.gateway_id for gateway in self.gateways]
        if len(gateway_ids) != len(set(gateway_ids)):
            raise ValueError("Gateway IDs must be unique.")

    def eligible_gateways(self, payment):
        """Return the gateways that can handle this payment, in original order."""
        return [
            gateway
            for gateway in self.gateways
            if gateway.supports_transaction(payment.payment_method, payment.amount)
        ]

    def choose(self, payment):
        """Pick one eligible gateway id for the payment, or None if none fit.

        This method is the only entry point the benchmark needs: it filters,
        delegates the choice to select(), and checks the answer.
        """
        candidates = self.eligible_gateways(payment)
        if not candidates:
            return None

        gateway_id = self.select(payment, candidates)

        # A strategy must never pick a gateway that was not offered to it.
        candidate_ids = [gateway.gateway_id for gateway in candidates]
        if gateway_id not in candidate_ids:
            raise ValueError(
                f"select() returned a gateway that is not eligible: {gateway_id!r}"
            )
        return gateway_id

    def select(self, payment, candidates):
        """Pick one candidate gateway id. Subclasses must implement this."""
        raise NotImplementedError

    def record_result(self, result):
        """Learn from a payment result.

        Baseline routers do nothing here; learning routers will override it.
        """
        return None
