"""Static rule router: always trusts the configured gateway numbers."""

from app.routing.base import Router


class StaticRuleRouter(Router):
    """Picks the eligible gateway that looks best in the configuration.

    Rule, with ties broken in this order:
    1. Highest configured success_rate.
    2. Lowest transaction_fee.
    3. Gateway order.

    It never looks at live performance, so it cannot react to a gateway
    that degrades or goes down.
    """

    name = "static_rules"

    def select(self, payment, candidates):
        """Return the best-looking candidate by the configured numbers."""
        best = candidates[0]
        for gateway in candidates[1:]:
            if gateway.success_rate > best.success_rate:
                best = gateway
            elif (
                gateway.success_rate == best.success_rate
                and gateway.transaction_fee < best.transaction_fee
            ):
                best = gateway
            # Equal rate and fee: keep the earlier gateway (gateway order).
        return best.gateway_id
