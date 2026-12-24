"""Thompson Sampling routers with ML estimates or a flat prior."""

import random

from app.gateways.failure_reasons import GATEWAY, failure_category
from app.gateways.payment_status import FAILED, SUCCESS
from app.routing.bandit_math import sample_gateway
from app.routing.bandit_state import BanditState
from app.routing.base import Router
from app.simulation.seeds import derive_seed
from config.bandit_config import (
    BANDIT_ONLY_PRIOR_MEAN,
    BANDIT_SEED_LABEL,
    DISCOUNT,
    PRIOR_STRENGTH,
)
from config.context_config import GATEWAY_IDS


class ThompsonRouter(Router):
    """Chooses a gateway by sampling from its live posterior.

    In ml_bandit mode each eligible gateway's prior mean comes from the
    predictor and is corrected by the bandit's live evidence. In bandit_only
    mode every gateway uses the same flat prior mean and no predictor is used.
    """

    MODES = ("ml_bandit", "bandit_only")

    def __init__(
        self,
        gateways,
        mode,
        seed,
        predictor=None,
        prior_strength=PRIOR_STRENGTH,
        discount=DISCOUNT,
    ):
        """Create a fresh router with its own bandit state and RNG."""
        if mode not in self.MODES:
            raise ValueError(f"mode must be one of {self.MODES}.")
        if mode == "ml_bandit" and predictor is None:
            raise ValueError("ml_bandit mode requires a predictor.")
        if mode == "bandit_only" and predictor is not None:
            raise ValueError("bandit_only mode must not receive a predictor.")

        super().__init__(gateways)
        self.mode = mode
        self.name = mode
        self.predictor = predictor
        self.prior_strength = prior_strength
        self.discount = discount
        self.bandit = BanditState(discount=discount)
        # A private generator, never shared with simulators or other routers.
        self._rng = random.Random(derive_seed(seed, BANDIT_SEED_LABEL))
        self.last_scores = {}
        self.last_means = {}
        self.last_expected = {}
        # payment_id -> (chosen gateway_id, expected probability used).
        self._routed = {}

    def select(self, payment, candidates):
        """Sample one score per eligible gateway and return the best."""
        if not candidates:
            return None

        expected_by_gateway = {}
        means = {}
        samples = {}
        for gateway in candidates:
            gateway_id = gateway.gateway_id
            if self.mode == "ml_bandit":
                p_expected = self.predictor.predict(payment, gateway_id)
            else:
                p_expected = BANDIT_ONLY_PRIOR_MEAN

            sample, mean, alpha, beta = sample_gateway(
                self._rng,
                p_expected,
                self.bandit.evidence(gateway_id),
                self.prior_strength,
            )
            expected_by_gateway[gateway_id] = p_expected
            means[gateway_id] = mean
            samples[gateway_id] = sample

        self.last_expected = expected_by_gateway
        self.last_means = means
        self.last_scores = samples

        # Highest sample wins; ties go to the first gateway in GATEWAY_IDS.
        order = {gateway_id: index for index, gateway_id in enumerate(GATEWAY_IDS)}
        chosen = candidates[0].gateway_id
        for gateway in candidates[1:]:
            gateway_id = gateway.gateway_id
            if samples[gateway_id] > samples[chosen]:
                chosen = gateway_id
            elif (
                samples[gateway_id] == samples[chosen]
                and order.get(gateway_id, len(order))
                < order.get(chosen, len(order))
            ):
                chosen = gateway_id

        self._routed[payment.payment_id] = (
            chosen,
            expected_by_gateway[chosen],
        )
        return chosen

    def record_result(self, result):
        """Learn from a final success or gateway failure, once per payment."""
        status = result.get("status")
        # Pending and UNKNOWN results resolve later; keep the routing entry
        # until the final outcome arrives.
        if status not in (SUCCESS, FAILED):
            return None

        payment_id = result.get("payment_id")
        routed = self._routed.pop(payment_id, None)
        if routed is None:
            return None

        gateway_id, expected = routed
        if status == SUCCESS:
            outcome = 1
        else:
            category = result.get("failure_category")
            if category is None and result.get("failure_reason") is not None:
                category = failure_category(result.get("failure_reason"))
            if category != GATEWAY:
                return None
            outcome = 0

        self.bandit.update(gateway_id, outcome, expected)
        return None
