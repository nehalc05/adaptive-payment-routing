"""Tests for the failure-category helper."""

import unittest

from app.gateways.failure_reasons import (
    CUSTOMER,
    GATEWAY,
    GATEWAY_ERROR,
    INELIGIBLE,
    INSUFFICIENT_FUNDS,
    TIMEOUT,
    UNKNOWN_OUTCOME,
    WRONG_UPI_PIN,
    failure_category,
)


class FailureCategoryTests(unittest.TestCase):
    """Each failure label maps to the category that drives retry rules."""

    def test_customer_side_failures(self):
        self.assertEqual(failure_category(INSUFFICIENT_FUNDS), CUSTOMER)
        self.assertEqual(failure_category(WRONG_UPI_PIN), CUSTOMER)

    def test_gateway_error(self):
        self.assertEqual(failure_category(GATEWAY_ERROR), GATEWAY)

    def test_timeout_is_unknown_outcome(self):
        self.assertEqual(failure_category(TIMEOUT), UNKNOWN_OUTCOME)

    def test_ineligible(self):
        self.assertEqual(failure_category(INELIGIBLE), INELIGIBLE)

    def test_no_reason_returns_none(self):
        self.assertIsNone(failure_category(None))


if __name__ == "__main__":
    unittest.main()
