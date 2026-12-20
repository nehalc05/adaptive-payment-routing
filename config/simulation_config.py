"""Simulation-wide settings.

SEED controls reproducibility: runs with the same seed produce the same results.
"""

SEED = 42

# Latency sampling: spread around the average, with a rare spike.
LATENCY_STDDEV_FRACTION = 0.15
LATENCY_SPIKE_PROBABILITY = 0.01
LATENCY_SPIKE_MULTIPLIER = 5

# A payment whose sampled latency passes this is treated as a timeout.
TIMEOUT_THRESHOLD_MS = 2000

# Customer-side failure probabilities.
CUSTOMER_INSUFFICIENT_FUNDS_PROBABILITY = 0.03
CUSTOMER_WRONG_UPI_PIN_PROBABILITY = 0.02  # UPI only

# How long an UNKNOWN (timed-out) payment takes to verify.
TIMEOUT_VERIFY_DELAY_SECONDS = 60
