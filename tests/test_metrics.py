"""Tests for the benchmark metrics, using hand-made records."""

import unittest

from app.evaluation.metrics import percentile, summarize, windowed_success_rate
from app.gateways.failure_reasons import (
    CUSTOMER,
    GATEWAY,
    GATEWAY_ERROR,
    INSUFFICIENT_FUNDS,
    TIMEOUT,
    UNKNOWN_OUTCOME,
)
from app.gateways.payment_status import FAILED, SUCCESS, UNKNOWN


def make_record(
    payment_id,
    payment_method="UPI",
    amount=100,
    gateway_id="GW_A",
    status=SUCCESS,
    failure_reason=None,
    failure_category=None,
    latency_ms=100,
    transaction_fee=0.0,
    was_unknown=False,
):
    """Build one record with sensible defaults."""
    return {
        "payment_id": payment_id,
        "payment_method": payment_method,
        "amount": amount,
        "gateway_id": gateway_id,
        "status": status,
        "failure_reason": failure_reason,
        "failure_category": failure_category,
        "latency_ms": latency_ms,
        "transaction_fee": transaction_fee,
        "was_unknown": was_unknown,
    }


class MetricsTests(unittest.TestCase):
    """Six records whose metrics can be worked out by hand."""

    def setUp(self):
        self.records = [
            # 1: plain success
            make_record("p1", latency_ms=100, transaction_fee=2.0),
            # 2: customer failure
            make_record(
                "p2", status=FAILED,
                failure_reason=INSUFFICIENT_FUNDS, failure_category=CUSTOMER,
                latency_ms=120,
            ),
            # 3: gateway failure
            make_record(
                "p3", payment_method="Cards", gateway_id="GW_B", status=FAILED,
                failure_reason=GATEWAY_ERROR, failure_category=GATEWAY,
                latency_ms=300,
            ),
            # 4: timed out first, then succeeded
            make_record("p4", latency_ms=80, transaction_fee=2.0, was_unknown=True),
            # 5: unroutable
            make_record(
                "p5", payment_method="Net Banking", amount=5, gateway_id=None,
                status=None, latency_ms=None, transaction_fee=None,
            ),
            # 6: still unresolved
            make_record(
                "p6", gateway_id="GW_D", status=UNKNOWN,
                failure_reason=TIMEOUT, failure_category=UNKNOWN_OUTCOME,
                latency_ms=2500, was_unknown=True,
            ),
        ]

    def test_counts(self):
        metrics = summarize(self.records)
        self.assertEqual(metrics["total_payments"], 6)
        self.assertEqual(metrics["routed"], 5)
        self.assertEqual(metrics["unroutable"], 1)
        self.assertEqual(metrics["successes"], 2)
        self.assertEqual(metrics["failures"], 2)
        self.assertEqual(metrics["unresolved"], 1)

    def test_rates(self):
        metrics = summarize(self.records)
        self.assertAlmostEqual(metrics["success_rate"], 0.4)
        # Customers caused one of the five routed payments.
        self.assertAlmostEqual(metrics["controllable_success_rate"], 0.5)

    def test_failure_breakdown(self):
        metrics = summarize(self.records)
        self.assertEqual(metrics["customer_failures"], 1)
        self.assertEqual(metrics["gateway_failures"], 1)
        self.assertEqual(metrics["timeouts"], 2)  # p4 and p6
        self.assertEqual(metrics["ineligible_rejections"], 0)

    def test_costs(self):
        metrics = summarize(self.records)
        self.assertEqual(metrics["total_fees"], 4.0)
        self.assertAlmostEqual(metrics["fee_per_success"], 2.0)

    def test_latency(self):
        metrics = summarize(self.records)
        self.assertAlmostEqual(metrics["average_latency_ms"], 620.0)
        self.assertEqual(metrics["p95_latency_ms"], 2500)

    def test_gateway_share(self):
        metrics = summarize(self.records)
        self.assertEqual(
            metrics["gateway_share"], {"GW_A": 3, "GW_B": 1, "GW_D": 1}
        )

    def test_success_rate_by_method(self):
        metrics = summarize(self.records)
        self.assertEqual(
            metrics["success_rate_by_method"],
            {"Cards": 0.0, "Net Banking": None, "UPI": 0.5},
        )

    def test_empty_list(self):
        metrics = summarize([])
        self.assertEqual(metrics["total_payments"], 0)
        self.assertEqual(metrics["routed"], 0)
        self.assertIsNone(metrics["success_rate"])
        self.assertIsNone(metrics["controllable_success_rate"])
        self.assertIsNone(metrics["fee_per_success"])
        self.assertIsNone(metrics["average_latency_ms"])
        self.assertIsNone(metrics["p95_latency_ms"])
        self.assertEqual(metrics["total_fees"], 0)
        self.assertEqual(metrics["gateway_share"], {})
        self.assertEqual(metrics["success_rate_by_method"], {})

    def test_percentile(self):
        self.assertIsNone(percentile([], 0.95))
        self.assertEqual(percentile([10], 0.95), 10)
        self.assertEqual(percentile([1, 2, 3, 4], 0.5), 2)
        self.assertEqual(percentile([1, 2, 3, 4], 0), 1)
        self.assertEqual(percentile([1, 2, 3, 4], 1), 4)
        # 0.95 * 20 is 19.000000000000004 in floating point; the rank must
        # still be 19, not 20.
        self.assertEqual(percentile(list(range(1, 21)), 0.95), 19)

    def test_percentile_rejects_bad_fraction(self):
        with self.assertRaises(ValueError):
            percentile([1, 2], 1.5)
        with self.assertRaises(ValueError):
            percentile([1, 2], -0.1)

    def test_windowed_success_rate(self):
        self.assertEqual(
            windowed_success_rate(self.records, 2),
            [(0, 0.5), (2, 0.5), (4, 0.0)],
        )
        self.assertEqual(
            windowed_success_rate(self.records, 4),
            [(0, 0.5), (4, 0.0)],
        )

    def test_window_without_routed_payments_is_none(self):
        unroutable = [self.records[4]]  # p5
        self.assertEqual(windowed_success_rate(unroutable, 1), [(0, None)])

    def test_windowed_rejects_bad_window(self):
        with self.assertRaises(ValueError):
            windowed_success_rate(self.records, 0)
        with self.assertRaises(TypeError):
            windowed_success_rate(self.records, 1.5)


if __name__ == "__main__":
    unittest.main()
