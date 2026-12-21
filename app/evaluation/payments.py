"""A simple simulated payment stream.

This is a placeholder generator: Phase 4 replaces it with a richer one
(for example, payments that depend on the hour or on the gateway mix).
"""

import random

from app.routing.payment import Payment
from app.simulation.seeds import derive_seed
from config.context_config import BANK_WEIGHTS, BANKS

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


def generate_payments(count, seed, with_banks=False):
    """Return a deterministic list of Payment objects.

    The same seed always produces the same stream. with_banks adds a bank to
    each payment using its own generator, so the method and amount stream is
    identical either way. This is a simple placeholder; Phase 4 replaces it
    with a richer generator.
    """
    if isinstance(count, bool) or not isinstance(count, int):
        raise TypeError("count must be an integer.")
    if count < 0:
        raise ValueError("count cannot be negative.")

    # Its own generator: never shared with simulators or routers.
    rng = random.Random(derive_seed(seed, "payment_stream"))
    # A second, separate generator so banks never disturb the payment stream.
    bank_rng = random.Random(derive_seed(seed, "payment_banks")) if with_banks else None

    band_weights = [band[0] for band in AMOUNT_BANDS]
    bank_weights = [BANK_WEIGHTS[bank] for bank in BANKS]

    payments = []
    for index in range(count):
        method = rng.choices(PAYMENT_METHODS, weights=PAYMENT_METHOD_WEIGHTS, k=1)[0]
        _, low, high = rng.choices(AMOUNT_BANDS, weights=band_weights, k=1)[0]
        amount = rng.randint(low, high)

        bank = None
        if with_banks:
            bank = bank_rng.choices(BANKS, weights=bank_weights, k=1)[0]

        payments.append(Payment(f"pay_{index:05d}", method, amount, bank=bank))
    return payments
