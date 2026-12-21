"""Simulation context helpers: simulated hour, buckets, bands and effects."""

from config.context_config import (
    AMOUNT_BANDS,
    BANKS,
    CONTEXT_EFFECT_RULES,
    DAY_LENGTH_SECONDS,
    GATEWAY_IDS,
    HOUR_BUCKETS,
)

_HOUR_BUCKET_NAMES = tuple(name for name, _, _ in HOUR_BUCKETS)
_AMOUNT_BAND_NAMES = tuple(name for name, _, _ in AMOUNT_BANDS)


def simulated_hour(clock):
    """Return the simulated hour (0-23) for the clock's current time.

    One simulated day lasts DAY_LENGTH_SECONDS and starts at hour 0 when the
    clock starts, so the hour wraps around after every simulated day.
    """
    elapsed_seconds = (clock.now() - clock.start_time).total_seconds()
    seconds_in_day = elapsed_seconds % DAY_LENGTH_SECONDS
    return int(seconds_in_day / DAY_LENGTH_SECONDS * 24)


def hour_bucket(hour):
    """Return the bucket name for an hour (0-23)."""
    if isinstance(hour, bool) or not isinstance(hour, int):
        raise ValueError("hour must be an integer.")
    for name, first, last in HOUR_BUCKETS:
        if first <= hour <= last:
            return name
    raise ValueError(f"hour must be between 0 and 23: {hour}")


def amount_band(amount):
    """Return the band name for an amount."""
    if isinstance(amount, bool) or not isinstance(amount, (int, float)):
        raise ValueError("amount must be a number.")
    if amount < 0:
        raise ValueError("amount cannot be negative.")
    for name, low, high in AMOUNT_BANDS:
        if amount >= low and (high is None or amount < high):
            return name
    raise ValueError(f"amount is outside every band: {amount}")


class ContextEffects:
    """Multiplies a gateway's success probability based on the context."""

    CONDITIONS = ("bank", "hour_bucket", "amount_band")

    def __init__(self, rules):
        """Validate the rules and keep copies of them."""
        self.rules = [self._validate_rule(rule) for rule in rules]

    @classmethod
    def _validate_rule(cls, rule):
        """Check one rule and return a copy of it."""
        if not isinstance(rule, dict):
            raise ValueError("Each rule must be a dictionary.")

        allowed_keys = {"gateway_id", "multiplier", *cls.CONDITIONS}
        unknown_keys = set(rule) - allowed_keys
        if unknown_keys:
            raise ValueError(f"Unknown rule keys: {sorted(unknown_keys)}")

        if rule.get("gateway_id") not in GATEWAY_IDS:
            raise ValueError(f"Unknown gateway id: {rule.get('gateway_id')!r}")

        conditions = [name for name in cls.CONDITIONS if name in rule]
        if len(conditions) != 1:
            raise ValueError("A rule must have exactly one condition.")

        multiplier = rule.get("multiplier")
        if isinstance(multiplier, bool) or not isinstance(multiplier, (int, float)):
            raise ValueError("multiplier must be a number.")
        if multiplier <= 0:
            raise ValueError("multiplier must be greater than 0.")

        if "bank" in rule and rule["bank"] not in BANKS:
            raise ValueError(f"Unknown bank: {rule['bank']!r}")
        if "hour_bucket" in rule and rule["hour_bucket"] not in _HOUR_BUCKET_NAMES:
            raise ValueError(f"Unknown hour bucket: {rule['hour_bucket']!r}")
        if "amount_band" in rule and rule["amount_band"] not in _AMOUNT_BAND_NAMES:
            raise ValueError(f"Unknown amount band: {rule['amount_band']!r}")

        return dict(rule)

    def multiplier(self, gateway_id, bank, hour, amount):
        """Return the product of every matching rule's multiplier.

        Returns 1.0 when no rule matches. A bank rule never matches when the
        bank is None.
        """
        bucket = hour_bucket(hour)
        band = amount_band(amount)

        result = 1.0
        for rule in self.rules:
            if rule["gateway_id"] != gateway_id:
                continue
            if "bank" in rule:
                if bank is None or rule["bank"] != bank:
                    continue
            if "hour_bucket" in rule and rule["hour_bucket"] != bucket:
                continue
            if "amount_band" in rule and rule["amount_band"] != band:
                continue
            result *= rule["multiplier"]
        return result


DEFAULT_CONTEXT_EFFECTS = ContextEffects(CONTEXT_EFFECT_RULES)
