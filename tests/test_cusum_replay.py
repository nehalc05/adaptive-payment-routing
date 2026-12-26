"""Tests for replaying recent bandit evidence after a CUSUM down alarm."""

import random
import unittest
from dataclasses import dataclass

from app.routing.cusum_detector import CusumDetector
from app.routing.payment import Payment
from app.routing.thompson_router import (
    REPLAY_HISTORY_LIMIT,
    ThompsonRouter,
)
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
RECOVERY_PAYMENT_COUNT = 2400
RECOVER_AT = 1200


class FixedPredictor:
    """Returns one fixed probability for every gateway."""

    def predict(self, payment, gateway_id):
        return STUB_PROBABILITY


class MapPredictor:
    """Returns configured probabilities for named gateways."""

    def __init__(self, probabilities):
        self.probabilities = probabilities

    def predict(self, payment, gateway_id):
        return self.probabilities[gateway_id]


def make_gateways(gateway_ids=None):
    """Build fresh gateways, optionally limited to the named ids."""
    wanted = set(GATEWAY_IDS if gateway_ids is None else gateway_ids)
    return [
        make_gateway(spec)
        for spec in GATEWAY_SPECS
        if spec["gateway_id"] in wanted
    ]


def make_payment(payment_id):
    return Payment(payment_id, "Cards", 500, bank="HDFC", hour=12)


def success_result(payment_id, gateway_id):
    return {
        "payment_id": payment_id,
        "gateway_id": gateway_id,
        "status": "SUCCESS",
        "failure_category": None,
        "failure_reason": None,
    }


def gateway_failure_result(payment_id, gateway_id):
    return {
        "payment_id": payment_id,
        "gateway_id": gateway_id,
        "status": "FAILED",
        "failure_category": "GATEWAY",
        "failure_reason": "GATEWAY_ERROR",
    }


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


def run_scenario(
    mode,
    reset_mode="plain",
    include_reset_mode=True,
    use_cusum=True,
    payment_count=PAYMENT_COUNT,
):
    """Run one fixed-seed scenario and record choices, outcomes and alarms."""
    gateways = [make_gateway(spec) for spec in GATEWAY_SPECS[:3]]
    detector = None
    if use_cusum:
        detector = CusumDetector(
            drift=CUSUM_DRIFT, threshold=CUSUM_THRESHOLD
        )
    options = {
        "seed": ROUTER_SEED,
        "predictor": FixedPredictor(),
        "prior_strength": PRIOR_STRENGTH,
        "discount": DISCOUNT,
        "cusum_detector": detector,
    }
    if include_reset_mode:
        options["reset_mode"] = reset_mode
    router = ThompsonRouter(gateways, "ml_bandit", **options)
    outcome_rng = random.Random(OUTCOME_SEED)
    choices = []
    successes = []
    alarm_events = []
    seen_alarms = 0

    for index in range(payment_count):
        payment = make_payment(f"cusum_{index:04d}")
        chosen = router.choose(payment)
        success = outcome_rng.random() < true_rate(chosen, index, mode)
        router.record_result(
            success_result(payment.payment_id, chosen)
            if success
            else gateway_failure_result(payment.payment_id, chosen)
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


def target_share(choices, start_index=0, end_index=None):
    """Return the target gateway's share of choices in the index range."""
    selected = choices[start_index:end_index]
    return selected.count(TARGET_GATEWAY) / len(selected)


def success_rate(successes, start_index=0, end_index=None):
    """Return the success rate in the index range."""
    selected = successes[start_index:end_index]
    return sum(selected) / len(selected)


def alarm_total(result):
    """Return the total number of CUSUM alarms recorded in a scenario."""
    return len(result.router.get_alarms())


def evidence_snapshot(router):
    """Return a copy of every gateway's bandit evidence."""
    return {
        gateway_id: router.bandit.evidence(gateway_id)
        for gateway_id in GATEWAY_IDS
    }


class CusumReplayMechanicsTests(unittest.TestCase):
    """Replay recomputes only the alarmed gateway from recent evidence."""

    def test_reset_mode_rejects_unknown_values(self):
        for value in (None, "", "PLAIN", "Reset", "replay_mode", 1):
            with self.subTest(reset_mode=value):
                with self.assertRaises(ValueError):
                    ThompsonRouter(
                        make_gateways(["GW_A"]),
                        "ml_bandit",
                        seed=ROUTER_SEED,
                        predictor=MapPredictor({"GW_A": 0.85}),
                        reset_mode=value,
                    )

    def test_replay_hand_computed_discounted_state_includes_trigger_once(self):
        discount = 0.9
        router = ThompsonRouter(
            make_gateways(["GW_A"]),
            "ml_bandit",
            seed=ROUTER_SEED,
            predictor=MapPredictor({"GW_A": 0.85}),
            discount=discount,
            cusum_detector=CusumDetector(
                drift=CUSUM_DRIFT, threshold=CUSUM_THRESHOLD
            ),
            reset_mode="replay",
        )
        # Two earlier successes are outside the 7-outcome down run.
        # The run is F, F, F, S, F, F, F; its final failure raises the alarm.
        outcomes = (
            True,
            True,
            False,
            False,
            False,
            True,
            False,
            False,
            False,
        )

        for index, success in enumerate(outcomes):
            payment = make_payment(f"hand_{index}")
            self.assertEqual(router.choose(payment), "GW_A")
            router.record_result(
                success_result(payment.payment_id, "GW_A")
                if success
                else gateway_failure_result(payment.payment_id, "GW_A")
            )
            if index < len(outcomes) - 1:
                self.assertEqual(router.get_alarms(), ())

        alarms = router.get_alarms()
        self.assertEqual(len(alarms), 1)
        alarm = alarms[0]
        self.assertEqual(alarm.payment_id, "hand_8")
        self.assertEqual(alarm.gateway_id, "GW_A")
        self.assertEqual(alarm.direction, "down")
        self.assertAlmostEqual(alarm.statistic, 4.6, places=12)
        self.assertEqual(alarm.run_length, 7)
        self.assertEqual(alarm.outcome_index, 9)
        self.assertEqual(alarm.action, "reset")

        # Hand-computed replay state: last 7 entries F,F,F,S,F,F,F with
        # expected 0.85 and discount 0.9. The success has three later
        # failures, so its weight is 0.9**3 and N is 1 + d + ... + d**6.
        expected_n = sum(discount**power for power in range(7))
        expected_s = discount**3
        expected_m = 0.85 * expected_n
        actual_s, actual_m, actual_n = router.bandit.evidence("GW_A")
        self.assertAlmostEqual(actual_s, expected_s, places=12)
        self.assertAlmostEqual(actual_m, expected_m, places=12)
        self.assertAlmostEqual(actual_n, expected_n, places=12)
        self.assertEqual(router._history["GW_A"], [])

    def test_replay_uses_available_history_and_keeps_history_bounded(self):
        discount = 0.9
        limit = 3
        router = ThompsonRouter(
            make_gateways(["GW_A"]),
            "ml_bandit",
            seed=ROUTER_SEED,
            predictor=MapPredictor({"GW_A": 0.85}),
            discount=discount,
            cusum_detector=CusumDetector(
                drift=CUSUM_DRIFT, threshold=CUSUM_THRESHOLD
            ),
            reset_mode="replay",
            history_limit=limit,
        )

        for index in range(6):
            payment = make_payment(f"bounded_{index}")
            self.assertEqual(router.choose(payment), "GW_A")
            router.record_result(
                gateway_failure_result(payment.payment_id, "GW_A")
            )
            self.assertLessEqual(len(router._history["GW_A"]), limit)
            if index < 5:
                self.assertEqual(router.get_alarms(), ())

        alarms = router.get_alarms()
        self.assertEqual(len(alarms), 1)
        alarm = alarms[0]
        self.assertEqual(alarm.direction, "down")
        self.assertEqual(alarm.run_length, 6)
        self.assertAlmostEqual(alarm.statistic, 4.8, places=12)

        # Only the last 3 of the 6 run entries were still in history.
        expected_n = 1 + discount + discount**2
        expected_s = 0.0
        expected_m = 0.85 * expected_n
        actual_s, actual_m, actual_n = router.bandit.evidence("GW_A")
        self.assertAlmostEqual(actual_s, expected_s, places=12)
        self.assertAlmostEqual(actual_m, expected_m, places=12)
        self.assertAlmostEqual(actual_n, expected_n, places=12)
        self.assertEqual(router._history["GW_A"], [])

        fresh = make_payment("bounded_fresh")
        self.assertEqual(router.choose(fresh), "GW_A")
        router.record_result(success_result(fresh.payment_id, "GW_A"))
        self.assertEqual(router._history["GW_A"], [(0.85, 1)])

    def test_replay_leaves_other_gateways_unchanged(self):
        router = ThompsonRouter(
            make_gateways(["GW_A", "GW_B"]),
            "ml_bandit",
            seed=ROUTER_SEED,
            predictor=MapPredictor({"GW_A": 0.98, "GW_B": 0.5}),
            cusum_detector=CusumDetector(
                drift=CUSUM_DRIFT, threshold=CUSUM_THRESHOLD
            ),
            reset_mode="replay",
        )
        router.bandit.update("GW_B", 0, 0.5)
        other_before = router.bandit.evidence("GW_B")

        for index in range(5):
            payment = make_payment(f"other_{index}")
            self.assertEqual(router.choose(payment), "GW_A")
            router.record_result(
                gateway_failure_result(payment.payment_id, "GW_A")
            )

        alarms = router.get_alarms()
        self.assertEqual(len(alarms), 1)
        self.assertEqual(alarms[0].gateway_id, "GW_A")
        self.assertEqual(alarms[0].direction, "down")
        self.assertEqual(alarms[0].action, "reset")
        self.assertEqual(router.bandit.evidence("GW_B"), other_before)
        self.assertEqual(router._history["GW_B"], [])

    def test_plain_mode_matches_default_and_returns_gateway_to_zero(self):
        default = ThompsonRouter(
            make_gateways(["GW_A"]),
            "ml_bandit",
            seed=ROUTER_SEED,
            predictor=MapPredictor({"GW_A": 0.85}),
            discount=0.9,
            cusum_detector=CusumDetector(
                drift=CUSUM_DRIFT, threshold=CUSUM_THRESHOLD
            ),
        )
        plain = ThompsonRouter(
            make_gateways(["GW_A"]),
            "ml_bandit",
            seed=ROUTER_SEED,
            predictor=MapPredictor({"GW_A": 0.85}),
            discount=0.9,
            cusum_detector=CusumDetector(
                drift=CUSUM_DRIFT, threshold=CUSUM_THRESHOLD
            ),
            reset_mode="plain",
        )
        self.assertEqual(default.reset_mode, "plain")

        for index in range(6):
            payment = make_payment(f"plain_{index}")
            self.assertEqual(default.choose(payment), "GW_A")
            self.assertEqual(plain.choose(payment), "GW_A")
            default.record_result(
                gateway_failure_result(payment.payment_id, "GW_A")
            )
            plain.record_result(
                gateway_failure_result(payment.payment_id, "GW_A")
            )

        self.assertEqual(default.get_alarms(), plain.get_alarms())
        self.assertEqual(
            default.get_alarms()[0].direction, "down"
        )
        self.assertEqual(default.bandit.evidence("GW_A"), (0.0, 0.0, 0.0))
        self.assertEqual(plain.bandit.evidence("GW_A"), (0.0, 0.0, 0.0))
        self.assertEqual(default._history["GW_A"], [])
        self.assertEqual(plain._history["GW_A"], [])


class CusumReplayScenarioTests(unittest.TestCase):
    """Compare plain and replay modes in the fixed-seed Step 4 scenarios."""

    @classmethod
    def setUpClass(cls):
        cls.degradation_plain = run_scenario("degrade", "plain")
        cls.degradation_replay = run_scenario("degrade", "replay")
        cls.stable_plain = run_scenario("stable", "plain")
        cls.stable_replay = run_scenario("stable", "replay")
        cls.recovery_plain = run_scenario(
            "recover", "plain", payment_count=RECOVERY_PAYMENT_COUNT
        )
        cls.recovery_replay = run_scenario(
            "recover", "replay", payment_count=RECOVERY_PAYMENT_COUNT
        )

    def test_plain_mode_scenario_matches_default_router(self):
        default = run_scenario("degrade", include_reset_mode=False)
        plain = self.degradation_plain
        self.assertEqual(default.choices, plain.choices)
        self.assertEqual(default.successes, plain.successes)
        self.assertEqual(default.router.get_alarms(), plain.router.get_alarms())
        self.assertEqual(
            default.router.alarm_summary(), plain.router.alarm_summary()
        )
        self.assertEqual(
            evidence_snapshot(default.router),
            evidence_snapshot(plain.router),
        )

    def test_degradation_plain_vs_replay(self):
        for label, result in (
            ("plain", self.degradation_plain),
            ("replay", self.degradation_replay),
        ):
            found = first_target_down(result, DROP_AT, PAYMENT_COUNT)
            self.assertIsNotNone(
                found,
                f"Expected a {TARGET_GATEWAY} down alarm after degradation "
                f"in {label} mode",
            )
            index, alarm = found
            self.assertEqual(alarm.direction, "down")
            self.assertEqual(alarm.action, "reset")
            all_delay = index - DROP_AT + 1
            own_delay = sum(
                1
                for position in range(DROP_AT, index + 1)
                if result.choices[position] == TARGET_GATEWAY
            )
            print(
                f"\n[replay-degrade] {label}: first {TARGET_GATEWAY} down "
                f"alarm at index {index}; delay={all_delay} payments, "
                f"{own_delay} {TARGET_GATEWAY} outcomes; "
                f"total_alarms={alarm_total(result)}; "
                f"summary={result.router.alarm_summary()}"
            )

        for label, result in (
            ("plain", self.degradation_plain),
            ("replay", self.degradation_replay),
        ):
            target_down = [
                (index, alarm)
                for index, alarm in result.alarm_events
                if index >= DROP_AT
                and alarm.gateway_id == TARGET_GATEWAY
                and alarm.direction == "down"
            ]
            print(
                f"[replay-degrade] {label}: overall_success="
                f"{success_rate(result.successes):.2%}, "
                f"post_change_success="
                f"{success_rate(result.successes, DROP_AT):.2%}, "
                f"{TARGET_GATEWAY}_overall_share="
                f"{target_share(result.choices):.2%}, "
                f"{TARGET_GATEWAY}_post_change_share="
                f"{target_share(result.choices, DROP_AT):.2%}, "
                f"{TARGET_GATEWAY}_post_down_alarms={len(target_down)}, "
                f"repeat_{TARGET_GATEWAY}_down_alarms="
                f"{max(0, len(target_down) - 1)}"
            )

    def test_stable_plain_vs_replay(self):
        for label, result in (
            ("plain", self.stable_plain),
            ("replay", self.stable_replay),
        ):
            summary = result.router.alarm_summary()
            summary_total = sum(
                counts["down"] + counts["up"]
                for counts in summary.values()
            )
            self.assertEqual(summary_total, alarm_total(result))
            print(
                f"\n[replay-stable] {label}: overall_success="
                f"{success_rate(result.successes):.2%}, "
                f"{TARGET_GATEWAY}_overall_share="
                f"{target_share(result.choices):.2%}, "
                f"total_false_alarms={alarm_total(result)}, "
                f"summary={summary}"
            )
            self.assertLessEqual(
                max(len(history) for history in result.router._history.values()),
                REPLAY_HISTORY_LIMIT,
            )

        self.assertTrue(
            all(
                not history
                for history in self.stable_plain.router._history.values()
            )
        )
        repeated = run_scenario("stable", "replay")
        self.assertEqual(repeated.choices, self.stable_replay.choices)
        self.assertEqual(repeated.successes, self.stable_replay.successes)
        self.assertEqual(
            repeated.router.get_alarms(),
            self.stable_replay.router.get_alarms(),
        )

    def test_recovery_plain_vs_replay(self):
        for label, result in (
            ("plain", self.recovery_plain),
            ("replay", self.recovery_replay),
        ):
            degraded_down = first_target_down(result, DROP_AT, RECOVER_AT)
            self.assertIsNotNone(
                degraded_down,
                f"Expected a {TARGET_GATEWAY} down alarm while degraded "
                f"in {label} mode",
            )
            up_after_recovery = [
                (index, alarm)
                for index, alarm in result.alarm_events
                if index >= RECOVER_AT
                and alarm.gateway_id == TARGET_GATEWAY
                and alarm.direction == "up"
            ]
            for _, alarm in result.alarm_events:
                if alarm.direction == "up":
                    self.assertEqual(alarm.action, "logged_only")
            print(
                f"\n[replay-recover] {label}: first_degraded_down_index="
                f"{degraded_down[0]}, overall_success="
                f"{success_rate(result.successes):.2%}, "
                f"post_recovery_success="
                f"{success_rate(result.successes, RECOVER_AT):.2%}, "
                f"{TARGET_GATEWAY}_degraded_share="
                f"{target_share(result.choices, DROP_AT, RECOVER_AT):.2%}, "
                f"{TARGET_GATEWAY}_post_recovery_share="
                f"{target_share(result.choices, RECOVER_AT):.2%}, "
                f"total_alarms={alarm_total(result)}, "
                f"summary={result.router.alarm_summary()}, "
                f"post_recovery_up_alarms="
                f"{len(up_after_recovery)}"
            )
            if up_after_recovery:
                index, alarm = up_after_recovery[0]
                print(
                    f"[replay-recover] {label}: up alarm at index {index}, "
                    f"delay={index - RECOVER_AT + 1} payments, "
                    f"run_length={alarm.run_length}"
                )
            else:
                print(
                    f"[replay-recover] {label}: no {TARGET_GATEWAY} up alarm "
                    "after recovery"
                )


if __name__ == "__main__":
    unittest.main()
