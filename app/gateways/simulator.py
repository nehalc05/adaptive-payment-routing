"""Gateway payment simulation, including delayed payment results."""

import random
from datetime import timedelta

from app.gateways.failure_reasons import GATEWAY_ERROR, INELIGIBLE
from app.gateways.gateway import normalize_payment_method
from app.gateways.payment_status import FAILED, PENDING, SUCCESS
from config.simulation_config import SEED


class GatewaySimulator:
    """Simulates payment attempts and tracks results that are still pending.

    Pending results are optional so existing callers retain immediate outcomes.
    Supply a simulated clock and a positive pending probability to enable them.
    """

    def __init__(
        self,
        gateway,
        clock=None,
        pending_probability=0.0,
        pending_delay_seconds=30,
        seed=SEED,
    ):
        if not isinstance(pending_probability, (int, float)):
            raise TypeError("pending_probability must be a number.")
        if not 0 <= pending_probability <= 1:
            raise ValueError("pending_probability must be between 0 and 1.")
        if not isinstance(pending_delay_seconds, (int, float)):
            raise TypeError("pending_delay_seconds must be a number.")
        if pending_delay_seconds <= 0:
            raise ValueError("pending_delay_seconds must be greater than 0.")
        if pending_probability > 0 and clock is None:
            raise ValueError("A simulated clock is required when pending results are enabled.")

        self.gateway = gateway
        self.clock = clock
        self.pending_probability = float(pending_probability)
        self.pending_delay_seconds = float(pending_delay_seconds)
        # Each simulator has its own seeded RNG so runs are reproducible.
        self._rng = random.Random(seed)
        self._pending_payments = {}

    def process_payment(self, payment_method, amount):
        """Start a payment and return its current result.

        Every result has the same keys. A pending result contains a
        transaction_id. Its final outcome is kept private until the simulated
        clock reaches its resolution time.
        """
        # Use the canonical method name everywhere so results can be grouped reliably.
        canonical_method = normalize_payment_method(payment_method)

        if not self.gateway.supports_transaction(canonical_method, amount):
            return self._result(
                FAILED,
                self.gateway.gateway_id,
                amount,
                canonical_method,
                failure_reason=INELIGIBLE,
            )

        final_status = SUCCESS if self._rng.random() < self.gateway.success_rate else FAILED
        final_reason = None if final_status == SUCCESS else GATEWAY_ERROR

        is_upi = canonical_method == "UPI"
        if (self.pending_probability and is_upi
                and self._rng.random() < self.pending_probability):
            transaction_id = f"txn_{self._rng.getrandbits(64):016x}"
            resolves_at = self.clock.now() + timedelta(seconds=self.pending_delay_seconds)
            self._pending_payments[transaction_id] = {
                **self._result(
                    PENDING,
                    self.gateway.gateway_id,
                    amount,
                    canonical_method,
                    transaction_id=transaction_id,
                    resolves_at=resolves_at,
                ),
                "_final_status": final_status,
                "_final_failure_reason": final_reason,
            }
            return self._public_result(self._pending_payments[transaction_id])

        return self._result(
            final_status,
            self.gateway.gateway_id,
            amount,
            canonical_method,
            failure_reason=final_reason,
        )

    def check_payment_status(self, transaction_id):
        """Return the latest result for a pending transaction, resolving it if due."""
        payment = self._pending_payments.get(transaction_id)
        if payment is None:
            raise KeyError(f"Unknown pending transaction: {transaction_id}")

        if payment["status"] == PENDING and self.clock.now() >= payment["resolves_at"]:
            payment["status"] = payment.pop("_final_status")
            payment["failure_reason"] = payment.pop("_final_failure_reason")

        return self._public_result(payment)

    def resolve_due_payments(self):
        """Resolve and return all pending payments whose delay has elapsed."""
        due_ids = [
            transaction_id
            for transaction_id, payment in self._pending_payments.items()
            if payment["status"] == PENDING and self.clock.now() >= payment["resolves_at"]
        ]
        return [self.check_payment_status(transaction_id) for transaction_id in due_ids]

    @staticmethod
    def _result(
        status,
        gateway_id,
        amount,
        payment_method,
        failure_reason=None,
        transaction_id=None,
        resolves_at=None,
    ):
        """Build a payment result with the complete, consistent set of keys."""
        return {
            "status": status,
            "gateway_id": gateway_id,
            "amount": amount,
            "payment_method": payment_method,
            "failure_reason": failure_reason,
            "transaction_id": transaction_id,
            "resolves_at": resolves_at,
        }

    @staticmethod
    def _public_result(payment):
        """Copy externally visible fields without exposing the scheduled outcome."""
        return {key: value for key, value in payment.items() if not key.startswith("_")}
