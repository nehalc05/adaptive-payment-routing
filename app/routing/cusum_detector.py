"""Standalone CUSUM change detector for gateway performance."""

import math
from dataclasses import dataclass

from config.context_config import GATEWAY_IDS
from config.cusum_config import CUSUM_DRIFT, CUSUM_THRESHOLD


def _validate_finite_number(name, value):
    """Raise ValueError unless value is a finite number (not a bool)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number.")
    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite.")


@dataclass(frozen=True)
class Alarm:
    """A CUSUM statistic crossing its threshold for one gateway."""

    gateway_id: str
    direction: str
    statistic: float
    run_length: int

    def to_dict(self):
        """Return a JSON-serialisable copy, rounding floats to 6 decimals."""
        return {
            "gateway_id": self.gateway_id,
            "direction": self.direction,
            "statistic": round(self.statistic, 6),
            "run_length": self.run_length,
        }


# Explicit alias for code that prefers the more descriptive name.
CusumAlarm = Alarm


class CusumDetector:
    """Tracks independent down and up CUSUM statistics for each gateway.

    Each gateway keeps two statistics and a consecutive-positive run counter
    for each. An alarm is returned when a statistic is strictly greater than
    the threshold; that gateway's state is then reset to zero.
    """

    def __init__(self, drift=CUSUM_DRIFT, threshold=CUSUM_THRESHOLD):
        """Create zeroed detector state for every configured gateway."""
        _validate_finite_number("drift", drift)
        _validate_finite_number("threshold", threshold)
        if drift < 0:
            raise ValueError("drift cannot be negative.")
        if threshold <= 0:
            raise ValueError("threshold must be greater than 0.")

        self.drift = float(drift)
        self.threshold = float(threshold)
        # gateway_id -> (down, up, down_run, up_run)
        self._state = {
            gateway_id: (0.0, 0.0, 0, 0) for gateway_id in GATEWAY_IDS
        }

    def _check_gateway(self, gateway_id):
        """Raise ValueError unless the gateway id is configured."""
        if gateway_id not in self._state:
            raise ValueError(f"Unknown gateway id: {gateway_id!r}")

    def _validate_update(self, gateway_id, p_expected, outcome):
        """Validate every update argument before any state can change."""
        self._check_gateway(gateway_id)
        _validate_finite_number("p_expected", p_expected)
        if not 0 <= p_expected <= 1:
            raise ValueError("p_expected must be between 0 and 1.")
        if (
            isinstance(outcome, bool)
            or not isinstance(outcome, int)
            or outcome not in (0, 1)
        ):
            raise ValueError("outcome must be exactly 0 or 1.")

    def update(self, gateway_id, p_expected, outcome):
        """Fold one outcome into a gateway and return an Alarm or None."""
        self._validate_update(gateway_id, p_expected, outcome)

        down, up, down_run, up_run = self._state[gateway_id]
        x = outcome - p_expected
        down = max(0.0, down - x - self.drift)
        up = max(0.0, up + x - self.drift)

        down_run = down_run + 1 if down > 0.0 else 0
        up_run = up_run + 1 if up > 0.0 else 0

        alarm = None
        if down > self.threshold:
            alarm = Alarm(gateway_id, "down", down, down_run)
        elif up > self.threshold:
            alarm = Alarm(gateway_id, "up", up, up_run)

        if alarm is not None:
            # After an alarm, reset only the gateway that alarmed.
            self._state[gateway_id] = (0.0, 0.0, 0, 0)
        else:
            self._state[gateway_id] = (down, up, down_run, up_run)
        return alarm

    def reset(self, gateway_id):
        """Clear one gateway's detector state."""
        self._check_gateway(gateway_id)
        self._state[gateway_id] = (0.0, 0.0, 0, 0)

    def get_state(self, gateway_id):
        """Return a copy of one gateway's detector state."""
        self._check_gateway(gateway_id)
        down, up, down_run, up_run = self._state[gateway_id]
        return {
            "down": down,
            "up": up,
            "down_run": down_run,
            "up_run": up_run,
        }
