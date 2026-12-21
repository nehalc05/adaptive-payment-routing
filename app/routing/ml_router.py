"""ML-only router: picks the gateway with the highest predicted success."""

from app.routing.base import Router


class MLRouter(Router):
    """Chooses the eligible gateway with the best predicted success probability.

    It never learns: the predictor is a fixed estimate trained offline.
    """

    name = "ml_only"

    def __init__(self, gateways, predictor):
        super().__init__(gateways)
        self.predictor = predictor
        # gateway_id -> probability for the last decision (for explanations).
        self.last_scores = {}

    def select(self, payment, candidates):
        """Return the best-ranked candidate."""
        ranked = self.predictor.rank(payment, candidates)
        self.last_scores = {
            gateway_id: probability for gateway_id, probability in ranked
        }
        # rank() sorts best first and keeps gateway order on ties.
        return ranked[0][0]

    def record_result(self, result):
        """Do nothing: the ML-only router never learns."""
        return None


def make_ml_router_factory(predictor):
    """Return a factory compatible with factory(gateways, router_seed)."""

    def factory(gateways, router_seed):
        return MLRouter(gateways, predictor)

    return factory
