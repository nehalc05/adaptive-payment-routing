"""Gateway payment simulation, including delayed payment results."""

import random
from datetime import timedelta
from statistics import NormalDist

from app.gateways.failure_reasons import (
    GATEWAY_ERROR,
    INELIGIBLE,
    INSUFFICIENT_FUNDS,
    TIMEOUT,
    WRONG_UPI_PIN,
    failure_category,
)
from app.gateways.gateway import normalize_payment_method
from app.gateways.payment_status import FAILED, PENDING, SUCCESS, UNKNOWN
from app.gateways.performance import GatewayPerformance
from app.simulation.context import simulated_hour
from config.simulation_config import (
    CUSTOMER_INSUFFICIENT_FUNDS_PROBABILITY,
    CUSTOMER_WRONG_UPI_PIN_PROBABILITY,
    LATENCY_SPIKE_MULTIPLIER,
    LATENCY_SPIKE_PROBABILITY,
    LATENCY_STDDEV_FRACTION,
    SEED,
    TIMEOUT_THRESHOLD_MS,
    TIMEOUT_VERIFY_DELAY_SECONDS,
)

# Statuses that wait in the pending store until their resolution time.
UNRESOLVED_STATUSES = (PENDING, UNKNOWN)


class GatewaySimulator:
    """Simulates payment attempts and tracks results that are still pending.

    Pending results are optional so existing callers retain immediate outcomes.
    Supply a simulated clock and a positive pending probability to enable them.
    Runtime success rate, latency and outage state come from GatewayPerformance.
    """

    def __init__(
        self,
        gateway,
        clock=None,
        pending_probability=0.0,
        pending_delay_seconds=30,
        seed=SEED,
        performance=None,
        latency_stddev_fraction=LATENCY_STDDEV_FRACTION,
        latency_spike_probability=LATENCY_SPIKE_PROBABILITY,
        latency_spike_multiplier=LATENCY_SPIKE_MULTIPLIER,
        timeout_threshold_ms=TIMEOUT_THRESHOLD_MS,
        insufficient_funds_probability=CUSTOMER_INSUFFICIENT_FUNDS_PROBABILITY,
        wrong_upi_pin_probability=CUSTOMER_WRONG_UPI_PIN_PROBABILITY,
        timeout_verify_delay_seconds=TIMEOUT_VERIFY_DELAY_SECONDS,
        schedule=None,
        context_effects=None,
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

        # Validate the latency and timeout settings.
        for name, value in (
            ("latency_stddev_fraction", latency_stddev_fraction),
            ("latency_spike_probability", latency_spike_probability),
            ("latency_spike_multiplier", latency_spike_multiplier),
            ("timeout_threshold_ms", timeout_threshold_ms),
        ):
            if not isinstance(value, (int, float)):
                raise TypeError(f"{name} must be a number.")
        if latency_stddev_fraction < 0:
            raise ValueError("latency_stddev_fraction cannot be negative.")
        if not 0 <= latency_spike_probability <= 1:
            raise ValueError("latency_spike_probability must be between 0 and 1.")
        if latency_spike_multiplier < 1:
            raise ValueError("latency_spike_multiplier must be at least 1.")
        if timeout_threshold_ms <= 0:
            raise ValueError("timeout_threshold_ms must be greater than 0.")

        # Validate the customer failure settings.
        for name, value in (
            ("insufficient_funds_probability", insufficient_funds_probability),
            ("wrong_upi_pin_probability", wrong_upi_pin_probability),
        ):
            if not isinstance(value, (int, float)):
                raise TypeError(f"{name} must be a number.")
            if not 0 <= value <= 1:
                raise ValueError(f"{name} must be between 0 and 1.")
        if not isinstance(timeout_verify_delay_seconds, (int, float)):
            raise TypeError("timeout_verify_delay_seconds must be a number.")
        if timeout_verify_delay_seconds <= 0:
            raise ValueError("timeout_verify_delay_seconds must be greater than 0.")
        if schedule is not None and clock is None:
            raise ValueError("A simulated clock is required when a schedule is provided.")
        if context_effects is not None and clock is None:
            raise ValueError("A simulated clock is required when context effects are enabled.")

        self.gateway = gateway
        self.clock = clock
        self.pending_probability = float(pending_probability)
        self.pending_delay_seconds = float(pending_delay_seconds)
        # Runtime performance: success rate, latency and outage state.
        self.performance = performance if performance is not None else GatewayPerformance(gateway)
        self.latency_stddev_fraction = float(latency_stddev_fraction)
        self.latency_spike_probability = float(latency_spike_probability)
        self.latency_spike_multiplier = float(latency_spike_multiplier)
        self.timeout_threshold_ms = float(timeout_threshold_ms)
        self.insufficient_funds_probability = float(insufficient_funds_probability)
        self.wrong_upi_pin_probability = float(wrong_upi_pin_probability)
        self.timeout_verify_delay_seconds = float(timeout_verify_delay_seconds)
        self.schedule = schedule
        self.context_effects = context_effects
        # Each simulator has its own seeded RNG so runs are reproducible.
        self._seed = seed
        self._rng = random.Random(seed)
        self._pending_payments = {}

    def process_payment(self, payment_method, amount, bank=None):
        """Start a payment and return its current result.

        Every result has the same keys. A pending or UNKNOWN result contains a
        transaction_id. Its final outcome is kept private until the simulated
        clock reaches its resolution time. `bank` is optional context that is
        only used when context effects are enabled.
        """
        # Apply any scheduled performance changes that are due.
        if self.schedule is not None:
            self.schedule.apply_due(self.clock.now())

        # Use the canonical method name everywhere so results can be grouped reliably.
        canonical_method = normalize_payment_method(payment_method)

        if not self.gateway.supports_transaction(canonical_method, amount):
            # Ineligible payments consume no random draws (D7).
            return self._result(
                FAILED,
                self.gateway.gateway_id,
                amount,
                canonical_method,
                failure_reason=INELIGIBLE,
            )

        # Fixed draw order (D7): every eligible payment consumes these draws
        # in the same order, whichever branch it takes.
        customer_roll = self._rng.random()       # customer failure
        customer_type_roll = self._rng.random()  # which customer failure
        gateway_roll = self._rng.random()        # gateway success/failure
        latency_draw = self._rng.random()        # latency sample
        spike_roll = self._rng.random()          # latency spike
        pending_roll = self._rng.random()        # pending decision (UPI only)

        # Latency is sampled around the current average from runtime performance.
        latency_ms = self._sample_latency(latency_draw, spike_roll)

        # Read the live success rate for this method from runtime performance.
        success_rate = self.performance.get_success_rate(canonical_method)

        # Optionally adjust the success probability for this payment's context.
        # This changes only the number the roll is compared with, never the draws.
        if self.context_effects is not None:
            multiplier = self.context_effects.multiplier(
                self.gateway.gateway_id, bank, simulated_hour(self.clock), amount
            )
            success_rate = min(max(success_rate * multiplier, 0.0), 1.0)

        is_upi = canonical_method == "UPI"

        # Customer-side failures are independent of the gateway: a confirmed
        # customer failure is never hidden by an outage or a timeout.
        if customer_roll < self.insufficient_funds_probability:
            return self._result(
                FAILED,
                self.gateway.gateway_id,
                amount,
                canonical_method,
                failure_reason=INSUFFICIENT_FUNDS,
                latency_ms=latency_ms,
            )
        if is_upi and customer_type_roll < self.wrong_upi_pin_probability:
            return self._result(
                FAILED,
                self.gateway.gateway_id,
                amount,
                canonical_method,
                failure_reason=WRONG_UPI_PIN,
                latency_ms=latency_ms,
            )

        # A gateway in a GATEWAY_ERROR outage fails fast.
        if self.performance.is_in_outage() and self.performance.outage_mode == GATEWAY_ERROR:
            return self._result(
                FAILED,
                self.gateway.gateway_id,
                amount,
                canonical_method,
                failure_reason=GATEWAY_ERROR,
                latency_ms=latency_ms,
            )

        # Timeout: the latency passed the threshold, or the gateway is in a
        # TIMEOUT outage. The outcome is unknown until it is verified.
        is_timeout_outage = (
            self.performance.is_in_outage() and self.performance.outage_mode == TIMEOUT
        )
        if self.clock is not None and (
            latency_ms > self.timeout_threshold_ms or is_timeout_outage
        ):
            return self._start_unknown(
                canonical_method, amount, latency_ms, gateway_roll, success_rate
            )

        final_status = SUCCESS if gateway_roll < success_rate else FAILED
        final_reason = None if final_status == SUCCESS else GATEWAY_ERROR
        final_fee = float(self.gateway.transaction_fee) if final_status == SUCCESS else 0.0

        if (self.pending_probability and is_upi
                and pending_roll < self.pending_probability):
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
                    latency_ms=latency_ms,
                ),
                "_final_status": final_status,
                "_final_failure_reason": final_reason,
                "_final_transaction_fee": final_fee,
            }
            return self._public_result(self._pending_payments[transaction_id])

        return self._result(
            final_status,
            self.gateway.gateway_id,
            amount,
            canonical_method,
            failure_reason=final_reason,
            latency_ms=latency_ms,
            transaction_fee=final_fee,
        )

    def check_payment_status(self, transaction_id):
        """Return the latest result for a pending transaction, resolving it if due."""
        payment = self._pending_payments.get(transaction_id)
        if payment is None:
            raise KeyError(f"Unknown pending transaction: {transaction_id}")

        if payment["status"] in UNRESOLVED_STATUSES and self.clock.now() >= payment["resolves_at"]:
            payment["status"] = payment.pop("_final_status")
            payment["failure_reason"] = payment.pop("_final_failure_reason")
            payment["failure_category"] = failure_category(payment["failure_reason"])
            payment["transaction_fee"] = payment.pop("_final_transaction_fee")

        return self._public_result(payment)

    def resolve_due_payments(self):
        """Resolve and return all pending payments whose delay has elapsed."""
        due_ids = [
            transaction_id
            for transaction_id, payment in self._pending_payments.items()
            if payment["status"] in UNRESOLVED_STATUSES and self.clock.now() >= payment["resolves_at"]
        ]
        return [self.check_payment_status(transaction_id) for transaction_id in due_ids]

    def reset(self):
        """Re-seed the random generator and clear pending payments."""
        self._rng = random.Random(self._seed)
        self._pending_payments.clear()

    def _start_unknown(self, payment_method, amount, latency_ms, gateway_roll, success_rate):
        """Store a timed-out payment and return its UNKNOWN result.

        The true outcome stays hidden until the verification delay passes.
        """
        # In a TIMEOUT outage the hidden outcome is always a failure.
        is_timeout_outage = (
            self.performance.is_in_outage() and self.performance.outage_mode == TIMEOUT
        )
        if is_timeout_outage:
            final_status = FAILED
        else:
            final_status = SUCCESS if gateway_roll < success_rate else FAILED
        final_reason = None if final_status == SUCCESS else GATEWAY_ERROR
        final_fee = float(self.gateway.transaction_fee) if final_status == SUCCESS else 0.0

        transaction_id = f"txn_{self._rng.getrandbits(64):016x}"
        resolves_at = self.clock.now() + timedelta(seconds=self.timeout_verify_delay_seconds)
        self._pending_payments[transaction_id] = {
            **self._result(
                UNKNOWN,
                self.gateway.gateway_id,
                amount,
                payment_method,
                failure_reason=TIMEOUT,
                transaction_id=transaction_id,
                resolves_at=resolves_at,
                latency_ms=latency_ms,
            ),
            "_final_status": final_status,
            "_final_failure_reason": final_reason,
            "_final_transaction_fee": final_fee,
        }
        return self._public_result(self._pending_payments[transaction_id])

    def _sample_latency(self, latency_draw, spike_roll):
        """Turn uniform draws into a latency sample in milliseconds."""
        average = self.performance.get_current_latency()

        # Map the uniform draw to a normal value with the inverse CDF.
        clamped = min(max(latency_draw, 1e-9), 1 - 1e-9)
        z = NormalDist().inv_cdf(clamped)
        latency_ms = average * (1 + self.latency_stddev_fraction * z)

        # Rare spike: multiply the latency.
        if spike_roll < self.latency_spike_probability:
            latency_ms *= self.latency_spike_multiplier

        # Never below 1 ms.
        return max(1.0, round(latency_ms, 2))

    @staticmethod
    def _result(
        status,
        gateway_id,
        amount,
        payment_method,
        failure_reason=None,
        transaction_id=None,
        resolves_at=None,
        latency_ms=None,
        transaction_fee=0.0,
    ):
        """Build a payment result with the complete, consistent set of keys."""
        return {
            "status": status,
            "gateway_id": gateway_id,
            "amount": amount,
            "payment_method": payment_method,
            "failure_reason": failure_reason,
            "failure_category": failure_category(failure_reason),
            "transaction_id": transaction_id,
            "resolves_at": resolves_at,
            "latency_ms": latency_ms,
            "transaction_fee": transaction_fee,
        }

    @staticmethod
    def _public_result(payment):
        """Copy externally visible fields without exposing the scheduled outcome."""
        return {key: value for key, value in payment.items() if not key.startswith("_")}
