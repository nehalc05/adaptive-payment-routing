"""Gateway simulation logic.

This module simulates payment processing outcomes for a gateway.
"""

import random


class GatewaySimulator:
    """Simulates processing payments through a single gateway."""

    def __init__(self, gateway):
        """Create a simulator for a specific Gateway object."""
        # Store the gateway this simulator will use.
        self.gateway = gateway

    def process_payment(self, payment_method, amount):
        """Simulate a payment attempt through the gateway.

        Returns a dictionary with the transaction result.
        """
        # First, check if the gateway can handle this payment method and amount.
        if not self.gateway.supports_transaction(payment_method, amount):
            return {
                "status": "failed",
                "gateway_id": self.gateway.gateway_id,
                "amount": amount,
                "payment_method": payment_method,
                "failure_reason": "Gateway does not support this payment method or amount.",
            }

        # The transaction is eligible, so simulate success or failure.
        # random.random() gives a number between 0.0 and 1.0.
        # If that number is less than the success_rate, we count it as a success.
        random_value = random.random()
        if random_value < self.gateway.success_rate:
            return {
                "status": "success",
                "gateway_id": self.gateway.gateway_id,
                "amount": amount,
                "payment_method": payment_method,
                "failure_reason": None,
            }

        # Otherwise, the simulated payment failed.
        return {
            "status": "failed",
            "gateway_id": self.gateway.gateway_id,
            "amount": amount,
            "payment_method": payment_method,
            "failure_reason": "Payment declined by gateway.",
        }
