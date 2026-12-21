"""A simple simulated payment stream.

This is a placeholder generator: Phase 4 replaces it with a richer one
(for example, payments that depend on the hour or on the gateway mix).
"""

import random

from app.routing.payment import Payment
from app.simulation.seeds import derive_seed

PAYMENT_METHODS = ("UPI", "Cards", "Net Banking")
PAYMENT_METHOD_WEIGHTS = (0.55, 0.30, 0.15)

# (weight, low, high) for each amount band, in INR.
AMOUNT_BANDS = (
    (0.02, 1, 9),           # micro - below most minimums
    (0.58, 10, 499),        # small
    (0.30, 500, 4999),      # medium
    (0.09, 5000, 49999),    # large
    (0.01, 50000, 250000),  # xlarge
)


def generate_payments(count, seed):
    """Return a deterministic list of Payment objects.

    The same seed always produces the same stream. This is a simple
    placeholder; Phase 4 replaces it with a richer generator.
    """
    if isinstance(count, bool) or not isinstance(count, int):
        raise TypeError("count must be an integer.")
    if count < 0:
        raise ValueError("count cannot be negative.")

    # Its own generator: never shared with simulators or routers.
    rng = random.Random(derive_seed(seed, "payment_stream"))

    band_weights = [band[0] for band in AMOUNT_BANDS]

    payments = []
    for index in range(count):
        method = rng.choices(PAYMENT_METHODS, weights=PAYMENT_METHOD_WEIGHTS, k=1)[0]
        _, low, high = rng.choices(AMOUNT_BANDS, weights=band_weights, k=1)[0]
        amount = rng.randint(low, high)
        payments.append(Payment(f"pay_{index:05d}", method, amount))
    return payments
