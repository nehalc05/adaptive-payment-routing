"""Adaptation tests for ThompsonRouter using a tiny self-contained harness."""

import random
import unittest

from app.routing.bandit_math import posterior_mean
from app.routing.bandit_state import BanditState
from app.routing.payment import Payment
from app.routing.thompson_router import ThompsonRouter
from config.bandit_config import DISCOUNT, PRIOR_STRENGTH
from config.gateway_config import GATEWAY_SPECS, make_gateway


TARGET_GATEWAY = "GW_B"
STUB_PROBABILITY = 0.85
PAYMENT_COUNT = 1200
DROP_AT = 600
AFTER_DROP_START = 600
AFTER_DROP_PAYMENT_COUNT = 400
ROUTER_SEED = 42
OUTCOME_SEED = 1234


class StubPredictor:
    """Returns the same probability for every payment and gateway."""

    def predict(self, payment, gateway_id):
        return STUB_PROBABILITY


def true_rate(gateway_id, payment_index):
    """Return the chosen gateway's hidden true success rate."""
    if gateway_id == TARGET_GATEWAY:
        return 0.9 if payment_index < DROP_AT else 0.3
    return 0.85


def run_harness(discount=DISCOUNT):
    """Run 1200 payments on three gateways and return the choice ids."""
    gateways = [make_gateway(spec) for spec in GATEWAY_SPECS[:3]]
    router = ThompsonRouter(
        gateways,
        "ml_bandit",
        seed=ROUTER_SEED,
        predictor=StubPredictor(),
        discount=discount,
    )
    outcome_rng = random.Random(OUTCOME_SEED)
    choices = []

    for index in range(PAYMENT_COUNT):
        payment = Payment(
            f"adapt_{index:04d}", "Cards", 500, bank="HDFC", hour=12
        )
        chosen = router.choose(payment)
        success = outcome_rng.random() < true_rate(chosen, index)
        router.record_result(
            {
                "payment_id": payment.payment_id,
                "gateway_id": chosen,
                "status": "SUCCESS" if success else "FAILED",
                "failure_category": None if success else "GATEWAY",
                "failure_reason": None if success else "GATEWAY_ERROR",
            }
        )
        choices.append(chosen)

    return choices


def target_share(choices):
    """Return the target gateway's share in a sequence of choices."""
    return choices.count(TARGET_GATEWAY) / len(choices)


class ThompsonAdaptationTests(unittest.TestCase):
    """The live correction lets ThompsonRouter react to a degraded gateway."""

    def test_before_drop_target_share_is_above_25_percent(self):
        choices = run_harness()
        before = target_share(choices[:DROP_AT])
        self.assertGreater(before, 0.25)

    def test_after_drop_share_drops_by_at_least_15_points(self):
        choices = run_harness()
        before = target_share(choices[:DROP_AT])
        after_choices = choices[
            AFTER_DROP_START : AFTER_DROP_START + AFTER_DROP_PAYMENT_COUNT
        ]
        after = target_share(after_choices)

        self.assertLessEqual(after, before - 0.15)

    def test_discount_one_keeps_higher_degraded_share_than_0995(self):
        fast = run_harness(discount=0.995)
        slow = run_harness(discount=1.0)
        after_start = AFTER_DROP_START
        after_end = AFTER_DROP_START + AFTER_DROP_PAYMENT_COUNT

        fast_share = target_share(fast[after_start:after_end])
        slow_share = target_share(slow[after_start:after_end])

        self.assertGreater(slow_share, fast_share)

    def test_discounting_lowers_posterior_mean_after_failures(self):
        fast = BanditState(discount=0.99)
        slow = BanditState(discount=1.0)
        for _ in range(300):
            fast.update(TARGET_GATEWAY, 1, STUB_PROBABILITY)
            slow.update(TARGET_GATEWAY, 1, STUB_PROBABILITY)
        for _ in range(300):
            fast.update(TARGET_GATEWAY, 0, STUB_PROBABILITY)
            slow.update(TARGET_GATEWAY, 0, STUB_PROBABILITY)

        fast_mean = posterior_mean(
            STUB_PROBABILITY,
            *fast.evidence(TARGET_GATEWAY),
            PRIOR_STRENGTH,
        )
        slow_mean = posterior_mean(
            STUB_PROBABILITY,
            *slow.evidence(TARGET_GATEWAY),
            PRIOR_STRENGTH,
        )

        self.assertLess(fast_mean, slow_mean)

    def test_running_harness_twice_gives_identical_choices(self):
        first = run_harness()
        second = run_harness()
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
