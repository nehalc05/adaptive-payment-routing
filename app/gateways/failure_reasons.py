"""Failure reason labels used in payment results.

Every reason is produced by the simulator: INSUFFICIENT_FUNDS and WRONG_UPI_PIN
from customer-failure probabilities (the PIN one only for UPI), GATEWAY_ERROR
from gateway declines or outages, TIMEOUT from timeouts, and INELIGIBLE for an
unsupported method or amount.

Each reason belongs to a category that says what a router should do next.
"""

INSUFFICIENT_FUNDS = "INSUFFICIENT_FUNDS"
WRONG_UPI_PIN = "WRONG_UPI_PIN"
GATEWAY_ERROR = "GATEWAY_ERROR"
TIMEOUT = "TIMEOUT"
INELIGIBLE = "INELIGIBLE"

# Failure categories.
CUSTOMER = "CUSTOMER"
GATEWAY = "GATEWAY"
UNKNOWN_OUTCOME = "UNKNOWN_OUTCOME"
# INELIGIBLE doubles as its own category: rejected before sending.

FAILURE_CATEGORIES = {
    INSUFFICIENT_FUNDS: CUSTOMER,
    WRONG_UPI_PIN: CUSTOMER,
    GATEWAY_ERROR: GATEWAY,
    TIMEOUT: UNKNOWN_OUTCOME,
    INELIGIBLE: INELIGIBLE,
}


def failure_category(reason):
    """Return the category for a failure reason.

    Returns None when there is no failure reason. Unknown labels raise a
    ValueError so mistakes are visible.
    """
    if reason is None:
        return None
    if reason not in FAILURE_CATEGORIES:
        raise ValueError(f"Unknown failure reason: {reason!r}")
    return FAILURE_CATEGORIES[reason]
