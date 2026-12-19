"""Failure reason labels used in payment results.

Only INELIGIBLE and GATEWAY_ERROR are produced so far. The others are
reserved for later phases (customer-side failures, timeouts, retries).
"""

INSUFFICIENT_FUNDS = "INSUFFICIENT_FUNDS"
WRONG_UPI_PIN = "WRONG_UPI_PIN"
GATEWAY_ERROR = "GATEWAY_ERROR"
TIMEOUT = "TIMEOUT"
INELIGIBLE = "INELIGIBLE"
