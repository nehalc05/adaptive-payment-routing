"""Payment requests used by routers."""

from dataclasses import dataclass

from app.gateways.gateway import normalize_payment_method


@dataclass(frozen=True)
class Payment:
    """A single payment request.

    Immutable once created: routers receive it but must never change it.
    """

    payment_id: str
    payment_method: str
    amount: float

    def __post_init__(self):
        """Validate the fields and store the canonical method name."""
        if not isinstance(self.payment_id, str):
            raise TypeError("payment_id must be a string.")
        if not self.payment_id.strip():
            raise ValueError("payment_id cannot be empty.")

        # bool is a subclass of int, so reject it explicitly.
        if isinstance(self.amount, bool) or not isinstance(self.amount, (int, float)):
            raise TypeError("amount must be a number.")
        if self.amount <= 0:
            raise ValueError("amount must be greater than 0.")

        # The dataclass is frozen, so normal assignment is blocked.
        # object.__setattr__ lets us store the canonical method name once.
        object.__setattr__(
            self, "payment_method", normalize_payment_method(self.payment_method)
        )
