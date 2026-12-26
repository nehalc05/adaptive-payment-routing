"""Fixed-seed adaptation scenarios for the CUSUM change detector.

The numbers printed by these tests are measurements from the simulator, not
tuned expectations. Assertions cover only the behaviour that should hold
reliably: a down alarm appears on the degraded gateway while it is degraded.
"""

import random
import unittest
from dataclasses import dataclass

from app.routing.cusum_detector import CusumDetector
from app.routing.payment import Payment
from app.routing.thompson_router import ThompsonRouter
from config.bandit_config import DISCOUNT, PRIOR_STRENGTH
from config.context_config import GATEWAY_IDS
from config.cusum_config import CUSUM_DRIFT, CUSUM_THRESHOLD
from config.gateway_config import GATEWAY_SPECS, make_gateway


TARGET_GATEWAY = "GW_B"
STUB_PROBABILITY = 0.85
TARGET_BEFORE_RATE = 0.90
TARGET_DEGRADED_RATE = 0.30
OTHER_GATEWAY_RATE = 0.85

ROUTER_SEED = 42
OUTCOME_SEED = 1234
PAYMENT_COUNT = 1200
DROP_AT = 600

# Recovery needs more payments so the target gateway can show an up alarm.
RECOVERY_PAYMENT_COUNT = 2400
RECOVER_AT = 1200


class StubPredictor:
    """Returns the same probability for every payment and gateway."""

    def predict(self, payment, gateway_id):
        return STUB_PROBABILITY


@dataclass(frozen=True)
class ScenarioResult:
    """Outcomes of one fixed-seed scenario run."""

    router: ThompsonRouter
    choices: tuple
    successes: tuple
    alarm_events: tuple


def true_rate(gateway_id, index, mode):
    """Return the hidden success rate for one gateway at payment index."""
    if gateway_id != TARGET_GATEWAY:
        return OTHER_GATEWAY_RATE
    if mode == "stable":
        return TARGET_BEFORE_RATE
    if mode == "degrade":
        return TARGET_BEFORE_RATE if index < DROP_AT else TARGET_DEGRADED_RATE
    if mode == "recover":
        if index < DROP_AT:
            return TARGET_BEFORE_RATE
        if index < RECOVER_AT:
            return TARGET_DEGRADED_RATE
        return TARGET_BEFORE_RATE
    raise ValueError(f"Unknown scenario mode: {mode!r}")


def run_scenario(mode, use_cusum=True, payment_count=PAYMENT_COUNT):
    """Run one fixed-seed scenario and record choices, outcomes and alarms."""
    gateways = [make_gateway(spec) for spec in GATEWAY_SPECS[:3]]
    detector = None
    if use_cusum:
        detector = CusumDetector(
            drift=CUSUM_DRIFT, threshold=CUSUM_THRESHOLD
        )
    router = ThompsonRouter(
        gateways,
        "ml_bandit",
        seed=ROUTER_SEED,
        predictor=StubPredictor(),
        prior_strength=PRIOR_STRENGTH,
        discount=DISCOUNT,
        cusum_detector=detector,
    )
    outcome_rng = random.Random(OUTCOME_SEED)
    choices = []
    successes = []
    alarm_events = []
    seen_alarms = 0

    for index in range(payment_count):
        payment = Payment(
            f"cusum_{index:04d}", "Cards", 500, bank="HDFC", hour=12
        )
        chosen = router.choose(payment)
        success = outcome_rng.random() < true_rate(chosen, index, mode)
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
        successes.append(success)
        if len(router.alarms) > seen_alarms:
            for alarm in router.alarms[seen_alarms:]:
                alarm_events.append((index, alarm))
            seen_alarms = len(router.alarms)

    return ScenarioResult(
        router=router,
        choices=tuple(choices),
        successes=tuple(successes),
        alarm_events=tuple(alarm_events),
    )


def first_target_down(result, start_index, end_index=None):
    """Return the first target-gateway down alarm in the index range."""
    end = len(result.choices) if end_index is None else end_index
    for index, alarm in result.alarm_events:
        if (
            start_index <= index < end
            and alarm.gateway_id == TARGET_GATEWAY
            and alarm.direction == "down"
        ):
            return index, alarm
    return None


def target_share(choices, start_index, end_index=None):
    """Return the target gateway's share of choices in the index range."""
    selected = choices[start_index:end_index]
    return selected.count(TARGET_GATEWAY) / len(selected)


def success_rate(successes, start_index=0, end_index=None):
    """Return the success rate in the index range."""
    selected = successes[start_index:end_index]
    return sum(selected) / len(selected)


class CusumAdaptationTests(unittest.TestCase):
    """Fixed-seed CUSUM adaptation scenarios and their measurements."""

    @classmethod
    def setUpClass(cls):
        cls.degradation = run_scenario("degrade")
        cls.stable = run_scenario("stable")
        cls.recovery = run_scenario(
            "recover", payment_count=RECOVERY_PAYMENT_COUNT
        )
        cls.baseline = run_scenario("degrade", use_cusum=False)

    def test_degradation_measures_detection_delay(self):
        found = first_target_down(
            self.degradation, DROP_AT, PAYMENT_COUNT
        )
        self.assertIsNotNone(
            found,
            f"Expected a down alarm on {TARGET_GATEWAY} after degradation",
        )
        index, alarm = found
        all_payment_delay = index - DROP_AT + 1
        own_outcome_delay = sum(
            1
            for position in range(DROP_AT, index + 1)
            if self.degradation.choices[position] == TARGET_GATEWAY
        )

        self.assertGreaterEqual(index, DROP_AT)
        self.assertLess(index, PAYMENT_COUNT)
        self.assertEqual(alarm.gateway_id, TARGET_GATEWAY)
        self.assertEqual(alarm.direction, "down")
        self.assertEqual(alarm.action, "reset")
        self.assertGreater(all_payment_delay, 0)
        self.assertGreater(own_outcome_delay, 0)

        print(
            "\n[degradation] "
            f"{TARGET_GATEWAY} dropped to {TARGET_DEGRADED_RATE:.2f} at "
            f"payment index {DROP_AT} ({PAYMENT_COUNT} payments, "
            f"seeds {ROUTER_SEED}/{OUTCOME_SEED})."
        )
        print(
            f"[degradation] first {TARGET_GATEWAY} down alarm at payment "
            f"index {index}: delay = {all_payment_delay} post-change "
            f"payments, {own_outcome_delay} {TARGET_GATEWAY} outcomes "
            f"(statistic={alarm.statistic:.3f}, "
            f"run_length={alarm.run_length}, "
            f"outcome_index={alarm.outcome_index}, action={alarm.action})."
        )

    def test_stable_counts_false_alarms_per_gateway(self):
        summary = self.stable.router.alarm_summary()
        total = 0
        print(
            "\n[stable] No change over "
            f"{len(self.stable.choices)} payments; false alarms per gateway:"
        )
        for gateway_id in GATEWAY_IDS:
            counts = summary.get(gateway_id, {"down": 0, "up": 0})
            down = counts.get("down", 0)
            up = counts.get("up", 0)
            total += down + up
            print(
                f"[stable]   {gateway_id}: down={down}, up={up}"
            )
        print(f"[stable] total false alarms: {total}")

        repeated = run_scenario("stable")
        self.assertEqual(repeated.choices, self.stable.choices)
        self.assertEqual(repeated.successes, self.stable.successes)
        self.assertEqual(
            repeated.router.get_alarms(), self.stable.router.get_alarms()
        )
        self.assertEqual(total, len(self.stable.router.get_alarms()))

    def test_recovery_checks_for_up_alarm(self):
        degraded_down = first_target_down(
            self.recovery, DROP_AT, RECOVER_AT
        )
        self.assertIsNotNone(
            degraded_down,
            f"Expected a {TARGET_GATEWAY} down alarm while degraded",
        )
        up_events = [
            (index, alarm)
            for index, alarm in self.recovery.alarm_events
            if index >= RECOVER_AT
            and alarm.gateway_id == TARGET_GATEWAY
            and alarm.direction == "up"
        ]

        print(
            "\n[recovery] "
            f"{TARGET_GATEWAY} degraded from index {DROP_AT} to "
            f"{RECOVER_AT}, then recovered to {TARGET_BEFORE_RATE:.2f} "
            f"over {RECOVERY_PAYMENT_COUNT} payments."
        )
        print(
            f"[recovery] target share: degraded="
            f"{target_share(self.recovery.choices, DROP_AT, RECOVER_AT):.2%}, "
            f"after recovery="
            f"{target_share(self.recovery.choices, RECOVER_AT):.2%}"
        )
        if up_events:
            index, alarm = up_events[0]
            own_recovery_outcomes = sum(
                1
                for position in range(RECOVER_AT, index + 1)
                if self.recovery.choices[position] == TARGET_GATEWAY
            )
            print(
                f"[recovery] up alarm occurred at payment index {index}: "
                f"delay after recovery = {index - RECOVER_AT + 1} payments, "
                f"{own_recovery_outcomes} {TARGET_GATEWAY} outcomes, "
                f"run_length={alarm.run_length}, "
                f"action={alarm.action}."
            )
        else:
            print("[recovery] no up alarm occurred after recovery.")
        for _, alarm in up_events:
            self.assertEqual(alarm.action, "logged_only")

    def test_comparison_with_and_without_cusum(self):
        with_cusum = self.degradation
        without_cusum = self.baseline

        with_overall = success_rate(with_cusum.successes)
        without_overall = success_rate(without_cusum.successes)
        with_post = success_rate(with_cusum.successes, DROP_AT)
        without_post = success_rate(without_cusum.successes, DROP_AT)
        with_share = target_share(
            with_cusum.choices, DROP_AT, PAYMENT_COUNT
        )
        without_share = target_share(
            without_cusum.choices, DROP_AT, PAYMENT_COUNT
        )

        self.assertEqual(without_cusum.router.get_alarms(), ())
        self.assertGreater(len(with_cusum.router.get_alarms()), 0)
        self.assertIsNotNone(
            first_target_down(with_cusum, DROP_AT, PAYMENT_COUNT)
        )

        print(
            "\n[comparison] Same degradation run "
            f"({PAYMENT_COUNT} payments, seeds "
            f"{ROUTER_SEED}/{OUTCOME_SEED}):"
        )
        print(
            f"[comparison] without CUSUM: overall success="
            f"{without_overall:.2%}, post-change success="
            f"{without_post:.2%}, {TARGET_GATEWAY} post-change share="
            f"{without_share:.2%}"
        )
        print(
            f"[comparison] with CUSUM:    overall success="
            f"{with_overall:.2%}, post-change success={with_post:.2%}, "
            f"{TARGET_GATEWAY} post-change share={with_share:.2%}"
        )
        print(
            f"[comparison] difference: overall="
            f"{(with_overall - without_overall) * 100:+.2f} pp, "
            f"post-change={(with_post - without_post) * 100:+.2f} pp, "
            f"{TARGET_GATEWAY} post-change share="
            f"{(with_share - without_share) * 100:+.2f} pp"
        )


if __name__ == "__main__":
    unittest.main()
