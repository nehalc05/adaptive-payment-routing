"""Thompson Sampling routers with ML estimates or a flat prior."""

import random
from dataclasses import dataclass

from app.gateways.failure_reasons import CUSTOMER, GATEWAY, failure_category
from app.gateways.payment_status import FAILED, SUCCESS
from app.routing.bandit_math import sample_gateway
from app.routing.bandit_state import BanditState
from app.routing.base import Router
from app.simulation.seeds import derive_seed
from config.bandit_config import (
    BANDIT_ONLY_PRIOR_MEAN,
    BANDIT_SEED_LABEL,
    DISCOUNT,
    PRIOR_STRENGTH,
)
from config.context_config import GATEWAY_IDS


REPLAY_HISTORY_LIMIT = 100


def _rounded_map(values):
    """Return a copy of a gateway -> float map rounded to 6 decimals."""
    return {gateway_id: round(value, 6) for gateway_id, value in values.items()}


@dataclass(frozen=True)
class DecisionTrace:
    """One routing decision with the values used to make it."""

    payment_id: str
    mode: str
    eligible: tuple
    expected: dict
    alphas: dict
    betas: dict
    means: dict
    samples: dict
    chosen: str
    reason: str

    def to_dict(self):
        """Return a JSON-serialisable copy with floats rounded to 6 decimals."""
        return {
            "payment_id": self.payment_id,
            "mode": self.mode,
            "eligible": list(self.eligible),
            "expected": _rounded_map(self.expected),
            "alphas": _rounded_map(self.alphas),
            "betas": _rounded_map(self.betas),
            "means": _rounded_map(self.means),
            "samples": _rounded_map(self.samples),
            "chosen": self.chosen,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class OutcomeTrace:
    """One result callback and whether it changed the bandit's evidence."""

    payment_id: str
    gateway_id: str
    outcome_status: str
    used_for_update: bool
    note: str

    def to_dict(self):
        """Return a JSON-serialisable copy of the outcome trace."""
        return {
            "payment_id": self.payment_id,
            "gateway_id": self.gateway_id,
            "outcome_status": self.outcome_status,
            "used_for_update": self.used_for_update,
            "note": self.note,
        }


@dataclass(frozen=True)
class AlarmTrace:
    """One CUSUM alarm and the action the router took for it."""

    payment_id: str
    gateway_id: str
    direction: str
    statistic: float
    run_length: int
    outcome_index: int
    action: str

    def to_dict(self):
        """Return a JSON-serialisable copy, rounding floats to 6 decimals."""
        return {
            "payment_id": self.payment_id,
            "gateway_id": self.gateway_id,
            "direction": self.direction,
            "statistic": round(self.statistic, 6),
            "run_length": self.run_length,
            "outcome_index": self.outcome_index,
            "action": self.action,
        }


class ThompsonRouter(Router):
    """Chooses a gateway by sampling from its live posterior.

    In ml_bandit mode each eligible gateway's prior mean comes from the
    predictor and is corrected by the bandit's live evidence. In bandit_only
    mode every gateway uses the same flat prior mean and no predictor is used.
    """

    MODES = ("ml_bandit", "bandit_only")
    RESET_MODES = ("plain", "replay")

    def __init__(
        self,
        gateways,
        mode,
        seed,
        predictor=None,
        prior_strength=PRIOR_STRENGTH,
        discount=DISCOUNT,
        keep_log=False,
        cusum_detector=None,
        reset_mode="plain",
        history_limit=REPLAY_HISTORY_LIMIT,
    ):
        """Create a fresh router with its own bandit state and RNG."""
        if mode not in self.MODES:
            raise ValueError(f"mode must be one of {self.MODES}.")
        if mode == "ml_bandit" and predictor is None:
            raise ValueError("ml_bandit mode requires a predictor.")
        if mode == "bandit_only" and predictor is not None:
            raise ValueError("bandit_only mode must not receive a predictor.")
        if reset_mode not in self.RESET_MODES:
            raise ValueError(
                f"reset_mode must be one of {self.RESET_MODES}."
            )
        if (
            isinstance(history_limit, bool)
            or not isinstance(history_limit, int)
            or history_limit <= 0
        ):
            raise ValueError("history_limit must be a positive integer.")

        super().__init__(gateways)
        self.mode = mode
        self.name = mode
        self.predictor = predictor
        self.prior_strength = prior_strength
        self.discount = discount
        self.bandit = BanditState(discount=discount)
        # A private generator, never shared with simulators or other routers.
        self._rng = random.Random(derive_seed(seed, BANDIT_SEED_LABEL))
        self.last_scores = {}
        self.last_means = {}
        self.last_expected = {}
        # payment_id -> (chosen gateway_id, expected probability used).
        self._routed = {}
        self.keep_log = keep_log
        self.cusum_detector = cusum_detector
        self.reset_mode = reset_mode
        self.history_limit = history_limit
        self._history = {gateway_id: [] for gateway_id in GATEWAY_IDS}
        self.decisions = []
        self.outcomes = []
        self.alarms = []
        self._outcome_index = 0
        self.last_decision = None

    def select(self, payment, candidates):
        """Sample one score per eligible gateway and return the best."""
        if not candidates:
            return None

        expected_by_gateway = {}
        alphas = {}
        betas = {}
        means = {}
        samples = {}
        for gateway in candidates:
            gateway_id = gateway.gateway_id
            if self.mode == "ml_bandit":
                p_expected = self.predictor.predict(payment, gateway_id)
            else:
                p_expected = BANDIT_ONLY_PRIOR_MEAN

            sample, mean, alpha, beta = sample_gateway(
                self._rng,
                p_expected,
                self.bandit.evidence(gateway_id),
                self.prior_strength,
            )
            expected_by_gateway[gateway_id] = p_expected
            alphas[gateway_id] = alpha
            betas[gateway_id] = beta
            means[gateway_id] = mean
            samples[gateway_id] = sample

        self.last_expected = expected_by_gateway
        self.last_means = means
        self.last_scores = samples

        # Highest sample wins; ties go to the first gateway in GATEWAY_IDS.
        order = {gateway_id: index for index, gateway_id in enumerate(GATEWAY_IDS)}
        chosen = candidates[0].gateway_id
        for gateway in candidates[1:]:
            gateway_id = gateway.gateway_id
            if samples[gateway_id] > samples[chosen]:
                chosen = gateway_id
            elif (
                samples[gateway_id] == samples[chosen]
                and order.get(gateway_id, len(order))
                < order.get(chosen, len(order))
            ):
                chosen = gateway_id

        expected = expected_by_gateway[chosen]
        mean = means[chosen]
        sample = samples[chosen]
        model_label = "ML" if self.mode == "ml_bandit" else "prior"
        reason = (
            f"{chosen} chosen: {model_label} {expected:.2f}, "
            f"live adj {mean - expected:+.2f}, sample {sample:.2f}"
        )
        trace = DecisionTrace(
            payment_id=payment.payment_id,
            mode=self.mode,
            eligible=tuple(gateway.gateway_id for gateway in candidates),
            expected=expected_by_gateway,
            alphas=alphas,
            betas=betas,
            means=means,
            samples=samples,
            chosen=chosen,
            reason=reason,
        )
        self.last_decision = trace
        if self.keep_log:
            self.decisions.append(trace)

        self._routed[payment.payment_id] = (chosen, expected)
        return chosen

    def _append_outcome(
        self, payment_id, gateway_id, outcome_status, used_for_update, note
    ):
        """Append an OutcomeTrace when logging is enabled."""
        if not self.keep_log:
            return
        self.outcomes.append(
            OutcomeTrace(
                payment_id=payment_id,
                gateway_id=gateway_id,
                outcome_status=outcome_status,
                used_for_update=used_for_update,
                note=note,
            )
        )

    def _record_history(self, gateway_id, expected, outcome):
        """Append one learned outcome to the bounded replay history."""
        if self.reset_mode != "replay":
            return
        history = self._history[gateway_id]
        history.append((expected, outcome))
        if len(history) > self.history_limit:
            del history[: len(history) - self.history_limit]

    def _replay_and_reset(self, gateway_id, run_length):
        """Reset one gateway and replay its last run_length outcomes."""
        history = self._history[gateway_id]
        replay = history[-run_length:] if run_length > 0 else []
        self.bandit.reset(gateway_id)
        for expected, outcome in replay:
            self.bandit.update(gateway_id, outcome, expected)
        history.clear()

    def _apply_cusum(self, payment_id, gateway_id, expected, outcome):
        """Feed one bandit update to CUSUM and act on any resulting alarm."""
        if self.cusum_detector is None:
            return
        alarm = self.cusum_detector.update(gateway_id, expected, outcome)
        if alarm is None:
            return
        action = "reset" if alarm.direction == "down" else "logged_only"
        self.alarms.append(
            AlarmTrace(
                payment_id=payment_id,
                gateway_id=alarm.gateway_id,
                direction=alarm.direction,
                statistic=alarm.statistic,
                run_length=alarm.run_length,
                outcome_index=self._outcome_index,
                action=action,
            )
        )
        if alarm.direction == "down":
            if self.reset_mode == "replay":
                self._replay_and_reset(gateway_id, alarm.run_length)
            else:
                self.bandit.reset(gateway_id)

    def get_alarms(self):
        """Return the recorded CUSUM alarms as a read-only tuple."""
        return tuple(self.alarms)

    def alarm_summary(self):
        """Return alarm counts per gateway and direction."""
        summary = {}
        for alarm in self.alarms:
            counts = summary.setdefault(
                alarm.gateway_id, {"down": 0, "up": 0}
            )
            counts[alarm.direction] = counts.get(alarm.direction, 0) + 1
        return summary

    def record_result(self, result):
        """Learn from a final success or gateway failure, once per payment."""
        status = result.get("status")
        payment_id = result.get("payment_id")
        # Pending and UNKNOWN results resolve later; keep the routing entry
        # until the final outcome arrives.
        if status not in (SUCCESS, FAILED):
            return None

        routed = self._routed.pop(payment_id, None)
        if routed is None:
            self._append_outcome(
                payment_id,
                result.get("gateway_id"),
                status,
                False,
                "unknown payment: ignored",
            )
            return None

        gateway_id, expected = routed
        if status == SUCCESS:
            self.bandit.update(gateway_id, 1, expected)
            self._outcome_index += 1
            self._record_history(gateway_id, expected, 1)
            self._apply_cusum(payment_id, gateway_id, expected, 1)
            self._append_outcome(
                payment_id, gateway_id, status, True, "success: updated"
            )
            return None

        category = result.get("failure_category")
        if category is None and result.get("failure_reason") is not None:
            category = failure_category(result.get("failure_reason"))
        if category != GATEWAY:
            if category == CUSTOMER:
                note = "customer failure: not learned"
            else:
                note = "non-gateway failure: not learned"
            self._append_outcome(
                payment_id, gateway_id, status, False, note
            )
            return None

        self.bandit.update(gateway_id, 0, expected)
        self._outcome_index += 1
        self._record_history(gateway_id, expected, 0)
        self._apply_cusum(payment_id, gateway_id, expected, 0)
        self._append_outcome(
            payment_id, gateway_id, status, True, "gateway failure: updated"
        )
        return None
