"""Feature vectors for the ML success model."""

import math

from app.simulation.context import amount_band, hour_bucket
from config.context_config import AMOUNT_BANDS, BANKS, HOUR_BUCKETS
from config.gateway_config import GATEWAY_SPECS

# Gateway ids in configuration order.
GATEWAY_IDS = tuple(spec["gateway_id"] for spec in GATEWAY_SPECS)
METHODS = ("UPI", "Cards", "Net Banking")
HOUR_BUCKET_NAMES = tuple(name for name, _, _ in HOUR_BUCKETS)
AMOUNT_BAND_NAMES = tuple(name for name, _, _ in AMOUNT_BANDS)


def _one_hot(values, chosen):
    """Return a 0/1 list with a 1 where the value matches."""
    return [1.0 if value == chosen else 0.0 for value in values]


def _cross(first_values, first_chosen, second_values, second_chosen):
    """Return a 0/1 list for every pair, with 1 on the chosen pair."""
    return [
        1.0 if first == first_chosen and second == second_chosen else 0.0
        for first in first_values
        for second in second_values
    ]


def feature_names():
    """Return the ordered names of every feature column."""
    names = []
    names += [f"gateway={value}" for value in GATEWAY_IDS]
    names += [f"method={value}" for value in METHODS]
    names += [f"bank={value}" for value in BANKS]
    names += [f"hour_bucket={value}" for value in HOUR_BUCKET_NAMES]
    names += [f"amount_band={value}" for value in AMOUNT_BAND_NAMES]
    names += ["log10_amount"]

    names += [
        f"gateway_method={gateway}|{method}"
        for gateway in GATEWAY_IDS
        for method in METHODS
    ]
    names += [
        f"gateway_bank={gateway}|{bank}"
        for gateway in GATEWAY_IDS
        for bank in BANKS
    ]
    names += [
        f"gateway_hour_bucket={gateway}|{bucket}"
        for gateway in GATEWAY_IDS
        for bucket in HOUR_BUCKET_NAMES
    ]
    names += [
        f"gateway_amount_band={gateway}|{band}"
        for gateway in GATEWAY_IDS
        for band in AMOUNT_BAND_NAMES
    ]
    return names


def build_row_features(row):
    """Return one feature vector for a dataset row."""
    gateway_id = row["gateway_id"]
    method = row["payment_method"]
    bank = row["bank"]
    bucket = hour_bucket(row["hour"])
    band = amount_band(row["amount"])
    log_amount = math.log10(row["amount"])

    if gateway_id not in GATEWAY_IDS:
        raise ValueError(f"Unknown gateway: {gateway_id!r}")
    if method not in METHODS:
        raise ValueError(f"Unknown payment method: {method!r}")
    if bank not in BANKS:
        raise ValueError(f"Unknown bank: {bank!r}")

    features = []
    features += _one_hot(GATEWAY_IDS, gateway_id)
    features += _one_hot(METHODS, method)
    features += _one_hot(BANKS, bank)
    features += _one_hot(HOUR_BUCKET_NAMES, bucket)
    features += _one_hot(AMOUNT_BAND_NAMES, band)
    features.append(log_amount)

    features += _cross(GATEWAY_IDS, gateway_id, METHODS, method)
    features += _cross(GATEWAY_IDS, gateway_id, BANKS, bank)
    features += _cross(GATEWAY_IDS, gateway_id, HOUR_BUCKET_NAMES, bucket)
    features += _cross(GATEWAY_IDS, gateway_id, AMOUNT_BAND_NAMES, band)
    return features


def build_matrix(rows):
    """Return (features, labels) for a list of rows."""
    features = [build_row_features(row) for row in rows]
    labels = [row["label"] for row in rows]
    return features, labels
