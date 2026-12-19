"""Gateway model definitions.

This module defines the Gateway class used to represent a payment gateway.
"""

# Canonical payment method names, keyed by their normalized (lowercase) form.
PAYMENT_METHOD_NAMES = {
    "upi": "UPI",
    "cards": "Cards",
    "net banking": "Net Banking",
}


def normalize_payment_method(method):
    """Return the canonical payment method name.

    Matching is case-insensitive and ignores surrounding whitespace. Unknown
    methods are returned stripped but otherwise unchanged.
    """
    if not isinstance(method, str):
        return method
    cleaned = " ".join(method.strip().lower().split())
    return PAYMENT_METHOD_NAMES.get(cleaned, method.strip())


class Gateway:
    """Represents a single payment gateway and its basic properties."""

    def __init__(
        self,
        gateway_id,
        gateway_name,
        success_rate,
        average_latency,
        transaction_fee,
        supported_payment_methods,
        min_transaction_amount,
        max_transaction_amount,
    ):
        """Create a new Gateway with validated settings."""

        # Basic validation to make sure the gateway data makes sense.
        if success_rate < 0 or success_rate > 1:
            raise ValueError("success_rate must be between 0 and 1.")

        if average_latency < 0:
            raise ValueError("average_latency cannot be negative.")

        if transaction_fee < 0:
            raise ValueError("transaction_fee cannot be negative.")

        if min_transaction_amount > max_transaction_amount:
            raise ValueError(
                "min_transaction_amount cannot exceed max_transaction_amount."
            )

        # Store the gateway details as attributes.
        self.gateway_id = gateway_id
        self.gateway_name = gateway_name
        self.success_rate = success_rate
        self.average_latency = average_latency
        self.transaction_fee = transaction_fee
        self.supported_payment_methods = list(supported_payment_methods)
        self.min_transaction_amount = min_transaction_amount
        self.max_transaction_amount = max_transaction_amount

    def supports_transaction(self, payment_method, amount):
        """Check if this gateway can handle a payment method and amount.

        Returns True when the payment method is supported and the amount is
        within the gateway's allowed range. Otherwise returns False.
        """
        method = normalize_payment_method(payment_method)
        method_is_supported = method in self.supported_payment_methods
        amount_is_allowed = (
            self.min_transaction_amount <= amount <= self.max_transaction_amount
        )
        return method_is_supported and amount_is_allowed

    def __str__(self):
        """Return a readable description of the gateway."""
        methods = ", ".join(self.supported_payment_methods)
        return (
            f"Gateway(id={self.gateway_id}, name={self.gateway_name}, "
            f"success_rate={self.success_rate}, "
            f"average_latency={self.average_latency}ms, "
            f"transaction_fee={self.transaction_fee}, "
            f"methods=[{methods}], "
            f"amount_range={self.min_transaction_amount}-{self.max_transaction_amount})"
        )
