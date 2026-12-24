"""Discounted evidence kept per gateway by a bandit router."""

from config.bandit_config import DISCOUNT
from config.context_config import GATEWAY_IDS


class BanditState:
    """Discounted bandit evidence for every configured gateway.

    Each gateway keeps three floats: S (observed successes), M (sum of the
    expected probabilities) and N (count). Updating one gateway decays only
    that gateway's numbers; the others are left untouched.
    """

    def __init__(self, discount=DISCOUNT):
        """Create zeroed evidence for each gateway in GATEWAY_IDS."""
        if isinstance(discount, bool) or not isinstance(discount, (int, float)):
            raise ValueError("discount must be a number.")
        if not 0 < discount <= 1:
            raise ValueError("discount must be greater than 0 and at most 1.")
        self.discount = float(discount)
        self._evidence = {
            gateway_id: (0.0, 0.0, 0.0) for gateway_id in GATEWAY_IDS
        }

    def _check_gateway(self, gateway_id):
        """Raise ValueError unless the gateway id is configured."""
        if gateway_id not in self._evidence:
            raise ValueError(f"Unknown gateway id: {gateway_id!r}")

    def evidence(self, gateway_id):
        """Return an immutable (S, M, N) tuple for one gateway."""
        self._check_gateway(gateway_id)
        return self._evidence[gateway_id]

    def update(self, gateway_id, outcome, expected):
        """Record one outcome and expected probability for one gateway.

        outcome must be exactly 0 or 1 and expected must be between 0 and 1.
        Only the named gateway is decayed and updated.
        """
        self._check_gateway(gateway_id)
        if (
            isinstance(outcome, bool)
            or not isinstance(outcome, int)
            or outcome not in (0, 1)
        ):
            raise ValueError("outcome must be exactly 0 or 1.")
        if isinstance(expected, bool) or not isinstance(expected, (int, float)):
            raise ValueError("expected must be a number between 0 and 1.")
        if not 0 <= expected <= 1:
            raise ValueError("expected must be between 0 and 1.")

        successes, expected_sum, count = self._evidence[gateway_id]
        self._evidence[gateway_id] = (
            self.discount * successes + outcome,
            self.discount * expected_sum + expected,
            self.discount * count + 1.0,
        )

    def reset(self, gateway_id):
        """Set one gateway's evidence back to zeros."""
        self._check_gateway(gateway_id)
        self._evidence[gateway_id] = (0.0, 0.0, 0.0)
