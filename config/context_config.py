"""Simulation context settings: banks, hours and amount bands.

These values are simulated and illustrative.
"""

# Bank traffic mix. The weights add up to 1.
BANK_WEIGHTS = {
    "HDFC": 0.30,
    "SBI": 0.25,
    "ICICI": 0.20,
    "AXIS": 0.12,
    "KOTAK": 0.08,
    "OTHER": 0.05,
}

BANKS = tuple(BANK_WEIGHTS)

# One simulated day is 600 seconds: 300 payments at the 2 second tick.
# The simulated day starts at hour 0 when the clock starts.
DAY_LENGTH_SECONDS = 600

# Hour buckets: (name, first hour, last hour), inclusive.
HOUR_BUCKETS = (
    ("night", 0, 5),
    ("morning", 6, 11),
    ("afternoon", 12, 17),
    ("evening", 18, 23),
)

# Amount bands: (name, lowest amount, highest amount exclusive).
AMOUNT_BANDS = (
    ("small", 0, 500),
    ("medium", 500, 5000),
    ("large", 5000, None),
)

# Gateway IDs used by the context rules. This mirrors config/gateway_config.py
# and is repeated here to avoid a circular import.
GATEWAY_IDS = ("GW_A", "GW_B", "GW_C", "GW_D", "GW_E")

# Multipliers applied to a gateway's success probability by context.
# Each rule has exactly one condition: bank, hour_bucket or amount_band.
CONTEXT_EFFECT_RULES = [
    {"gateway_id": "GW_A", "bank": "HDFC", "multiplier": 0.82},
    {"gateway_id": "GW_B", "bank": "SBI", "multiplier": 0.80},
    {"gateway_id": "GW_C", "bank": "ICICI", "multiplier": 0.85},
    {"gateway_id": "GW_D", "bank": "AXIS", "multiplier": 0.85},
    {"gateway_id": "GW_E", "bank": "KOTAK", "multiplier": 0.85},
    {"gateway_id": "GW_A", "hour_bucket": "evening", "multiplier": 0.90},
    {"gateway_id": "GW_D", "hour_bucket": "evening", "multiplier": 0.88},
    {"gateway_id": "GW_B", "hour_bucket": "night", "multiplier": 0.90},
    {"gateway_id": "GW_E", "amount_band": "large", "multiplier": 0.85},
]
