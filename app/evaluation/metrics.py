"""Metrics for the benchmark.

A record is a dict with one entry per payment:

    payment_id, payment_method, amount, gateway_id (None when unroutable),
    status, failure_reason, failure_category, latency_ms, transaction_fee,
    was_unknown (True if the payment timed out at first, whatever its outcome)

This module knows nothing about routers: it only reads records.
"""

import math

from app.gateways.failure_reasons import (
    CUSTOMER,
    GATEWAY,
    INELIGIBLE,
)
from app.gateways.payment_status import FAILED, PENDING, SUCCESS, UNKNOWN


def percentile(values, fraction):
    """Return the nearest-rank percentile, or None for an empty list.

    No interpolation: the answer is always one of the values.
    """
    if fraction < 0 or fraction > 1:
        raise ValueError("fraction must be between 0 and 1.")
    if not values:
        return None

    ordered = sorted(values)
    # round() first so float noise (for example 19.000000000000004) cannot
    # push the rank to the next value.
    rank = math.ceil(round(fraction * len(ordered), 9))
    index = max(rank - 1, 0)
    return ordered[index]


def summarize(records):
    """Return aggregate metrics for a list of records.

    Ratios are None when their denominator is 0.
    """
    total_payments = len(records)
    routed_records = [record for record in records if record["gateway_id"] is not None]
    routed = len(routed_records)

    successes = sum(1 for record in routed_records if record["status"] == SUCCESS)
    failures = sum(1 for record in routed_records if record["status"] == FAILED)
    unresolved = sum(
        1 for record in routed_records if record["status"] in (PENDING, UNKNOWN)
    )

    customer_failures = sum(
        1 for record in routed_records if record["failure_category"] == CUSTOMER
    )
    gateway_failures = sum(
        1 for record in routed_records if record["failure_category"] == GATEWAY
    )
    timeouts = sum(1 for record in records if record["was_unknown"])
    ineligible_rejections = sum(
        1
        for record in records
        if record["status"] == FAILED and record["failure_category"] == INELIGIBLE
    )

    latencies = [
        record["latency_ms"]
        for record in routed_records
        if record["latency_ms"] is not None
    ]
    total_fees = round(
        sum(record["transaction_fee"] or 0.0 for record in routed_records), 2
    )

    gateway_share = {}
    for record in routed_records:
        gateway_id = record["gateway_id"]
        gateway_share[gateway_id] = gateway_share.get(gateway_id, 0) + 1
    gateway_share = dict(sorted(gateway_share.items()))

    success_rate_by_method = {}
    for method in sorted({record["payment_method"] for record in records}):
        method_records = [
            record for record in routed_records if record["payment_method"] == method
        ]
        method_successes = sum(
            1 for record in method_records if record["status"] == SUCCESS
        )
        success_rate_by_method[method] = (
            method_successes / len(method_records) if method_records else None
        )

    return {
        "total_payments": total_payments,
        "routed": routed,
        "unroutable": total_payments - routed,
        "successes": successes,
        "failures": failures,
        "unresolved": unresolved,
        "success_rate": successes / routed if routed else None,
        "controllable_success_rate": (
            successes / (routed - customer_failures)
            if routed - customer_failures > 0
            else None
        ),
        "customer_failures": customer_failures,
        "gateway_failures": gateway_failures,
        "timeouts": timeouts,
        "ineligible_rejections": ineligible_rejections,
        "total_fees": total_fees,
        "fee_per_success": total_fees / successes if successes else None,
        "average_latency_ms": sum(latencies) / len(latencies) if latencies else None,
        "p95_latency_ms": percentile(latencies, 0.95),
        "gateway_share": gateway_share,
        "success_rate_by_method": success_rate_by_method,
    }


def windowed_success_rate(records, window):
    """Return (start_index, success_rate) for each block of `window` records.

    The last block may be shorter. A block with no routed payments has rate
    None.
    """
    if isinstance(window, bool) or not isinstance(window, int):
        raise TypeError("window must be an integer.")
    if window <= 0:
        raise ValueError("window must be positive.")

    results = []
    for start in range(0, len(records), window):
        block = records[start:start + window]
        routed = [record for record in block if record["gateway_id"] is not None]
        if not routed:
            results.append((start, None))
            continue
        successes = sum(1 for record in routed if record["status"] == SUCCESS)
        results.append((start, successes / len(routed)))
    return results
