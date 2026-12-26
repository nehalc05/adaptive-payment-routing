"""Multi-seed benchmark of the chosen CUSUM settings.

The evaluation seeds, payment stream, scenarios and baseline router
factories are shared with app.benchmark_bandit. Baseline metrics come
from that module's own per-seed evaluation, so ml_only, bandit_only and
ml_bandit match app.benchmark_bandit exactly.
"""

import os
from concurrent.futures import ProcessPoolExecutor
from statistics import mean, pstdev

from app import benchmark_bandit
from app.benchmark_bandit import (
    EARLY_PAYMENT_COUNT,
    EVALUATION_SEEDS,
    PAYMENT_COUNT,
    SUMMARY_METRICS,
    TRAINING_COUNT,
    training_seed_for,
)
from app.evaluation.evaluator import run_evaluation
from app.evaluation.metrics import summarize
from app.evaluation.payments import generate_payments
from app.evaluation.report import format_context_effects
from app.evaluation.scenarios import SCENARIOS
from app.ml.predictor import SuccessPredictor
from app.ml.train import train_predictor_bundle
from app.routing.cusum_detector import CusumDetector
from app.routing.thompson_router import ThompsonRouter
from app.simulation.context import DEFAULT_CONTEXT_EFFECTS
from config.context_config import GATEWAY_IDS
from config.cusum_config import (
    CUSUM_DRIFT,
    CUSUM_RESET_MODE,
    CUSUM_THRESHOLD,
)

ROUTER_LABELS = ("ml_only", "bandit_only", "ml_bandit", "ml_bandit_cusum")
BASELINE_ROUTERS = ("ml_only", "bandit_only", "ml_bandit")
CUSUM_ROUTER = "ml_bandit_cusum"
SCENARIO_NAMES = ("stable", "disruption")

# (comparison label, window label, other router, metric prefix)
PAIRED_SPECS = tuple(
    (
        f"{CUSUM_ROUTER} - {other}",
        window,
        other,
        prefix,
    )
    for other in BASELINE_ROUTERS
    for window, prefix in (("full run", "full"), ("first 500", "early"))
)

# (label, gateway_id, start fraction, end fraction or None)
DISRUPTION_EVENTS = (
    ("GW_B outage", "GW_B", 0.20, 0.40),
    ("GW_A degradation", "GW_A", 0.40, None),
    ("GW_E timeout outage", "GW_E", 0.70, 0.80),
)


def _mean(values):
    """Return the mean of the non-None values, or None if there are none."""
    usable = [value for value in values if value is not None]
    return mean(usable) if usable else None


def _mean_and_std(values):
    """Return (mean, population std) of the non-None values, or Nones."""
    usable = [value for value in values if value is not None]
    if not usable:
        return (None, None)
    return (mean(usable), pstdev(usable))


def _event_window(start_fraction, end_fraction):
    """Return a short label for an event window in run fractions."""
    start = f"{start_fraction * 100:.0f}%"
    if end_fraction is None:
        return f"{start}-end"
    return f"{start}-{end_fraction * 100:.0f}%"


def _cusum_factory(predictor, created):
    """Return a fresh ml_bandit+CUSUM router factory using chosen settings."""
    def factory(gateways, router_seed):
        router = ThompsonRouter(
            gateways,
            "ml_bandit",
            router_seed,
            predictor=predictor,
            cusum_detector=CusumDetector(
                drift=CUSUM_DRIFT, threshold=CUSUM_THRESHOLD
            ),
            reset_mode=CUSUM_RESET_MODE,
        )
        created.append(router)
        return router

    return factory


def _evaluate_cusum(payments, predictor, seed, scenario_name):
    """Run ml_bandit_cusum on one scenario and return metrics and alarms."""
    routers = []
    run = run_evaluation(
        _cusum_factory(predictor, routers),
        payments,
        seed=seed,
        scenario=SCENARIOS[scenario_name],
        context_effects=DEFAULT_CONTEXT_EFFECTS,
    )
    full = run["metrics"]
    early = summarize(run["records"][:EARLY_PAYMENT_COUNT])
    routed = full["routed"]
    metrics = {
        "full_success": full["success_rate"],
        "full_controllable": full["controllable_success_rate"],
        "early_success": early["success_rate"],
        "early_controllable": early["controllable_success_rate"],
        "gateway_share": {
            gateway_id: (
                full["gateway_share"].get(gateway_id, 0) / routed
                if routed
                else None
            )
            for gateway_id in GATEWAY_IDS
        },
    }
    return metrics, routers[0].get_alarms(), run["records"]


def _detection_for_run(alarms, records, payment_count):
    """Measure first matching down alarm delay in each disruption event."""
    index_by_payment = {
        record["payment_id"]: index
        for index, record in enumerate(records)
    }
    events = []
    for label, gateway_id, start_fraction, end_fraction in DISRUPTION_EVENTS:
        start = int(round(start_fraction * payment_count))
        end = (
            payment_count
            if end_fraction is None
            else int(round(end_fraction * payment_count))
        )
        first_index = None
        for alarm in alarms:
            if alarm.direction != "down" or alarm.gateway_id != gateway_id:
                continue
            index = index_by_payment.get(alarm.payment_id)
            if index is None or index < start or index >= end:
                continue
            if first_index is None or index < first_index:
                first_index = index
        events.append(
            {
                "label": label,
                "gateway_id": gateway_id,
                "window": _event_window(start_fraction, end_fraction),
                "start": start,
                "end": end,
                "delay": None if first_index is None else first_index - start,
                "missed": first_index is None,
            }
        )
    return events


def _run_seed(seed, training_count, payment_count):
    """Train once and evaluate all four comparison routers on both scenarios."""
    bundle = train_predictor_bundle(
        seed=training_seed_for(seed), training_count=training_count
    )
    predictor = SuccessPredictor(bundle["model"], bundle["importances"])
    payments = generate_payments(payment_count, seed=seed, with_banks=True)

    # Reuse app.benchmark_bandit's evaluation path so the three baseline
    # routers produce exactly the same numbers as app.benchmark_bandit.
    baseline = benchmark_bandit._evaluate_seed(
        seed, predictor, payment_count
    )

    scenarios = {}
    for scenario_name in SCENARIO_NAMES:
        routers = {
            label: baseline[scenario_name][label]
            for label in BASELINE_ROUTERS
        }
        cusum_metrics, alarms, records = _evaluate_cusum(
            payments, predictor, seed, scenario_name
        )
        routers[CUSUM_ROUTER] = cusum_metrics

        down_alarms = [
            alarm for alarm in alarms if alarm.direction == "down"
        ]
        up_alarms = [alarm for alarm in alarms if alarm.direction == "up"]
        cusum_details = {
            "down_alarms": len(down_alarms),
            "up_alarms": len(up_alarms),
            "down_by_gateway": {
                gateway_id: sum(
                    1
                    for alarm in down_alarms
                    if alarm.gateway_id == gateway_id
                )
                for gateway_id in GATEWAY_IDS
            },
            "up_by_gateway": {
                gateway_id: sum(
                    1
                    for alarm in up_alarms
                    if alarm.gateway_id == gateway_id
                )
                for gateway_id in GATEWAY_IDS
            },
        }
        if scenario_name == "stable":
            # No gateway changes in stable, so every down alarm is false.
            cusum_details["false_down_alarms"] = len(down_alarms)
        else:
            cusum_details["detection"] = _detection_for_run(
                alarms, records, payment_count
            )
        scenarios[scenario_name] = {
            "routers": routers,
            "cusum": cusum_details,
        }
    return {"seed": seed, "scenarios": scenarios}


def _paired_rows(seed_results, scenario_name):
    """Build paired difference rows for ml_bandit_cusum vs each router."""
    rows = []
    for label, window, other_label, prefix in PAIRED_SPECS:
        success_pairs = []
        controllable_pairs = []
        for result in seed_results:
            routers = result["scenarios"][scenario_name]["routers"]
            left = routers[CUSUM_ROUTER]
            right = routers[other_label]

            left_success = left[f"{prefix}_success"]
            right_success = right[f"{prefix}_success"]
            if left_success is not None and right_success is not None:
                success_pairs.append((left_success, right_success))

            left_controllable = left[f"{prefix}_controllable"]
            right_controllable = right[f"{prefix}_controllable"]
            if (
                left_controllable is not None
                and right_controllable is not None
            ):
                controllable_pairs.append(
                    (left_controllable, right_controllable)
                )

        rows.append(
            {
                "label": label,
                "window": window,
                "controllable_difference": _mean(
                    [a - b for a, b in controllable_pairs]
                ),
                "controllable_wins": sum(
                    1 for a, b in controllable_pairs if a > b
                ),
                "success_difference": _mean(
                    [a - b for a, b in success_pairs]
                ),
                "success_wins": sum(
                    1 for a, b in success_pairs if a > b
                ),
                "seeds": len(seed_results),
            }
        )
    return rows


def _aggregate_stable_cusum(seed_results):
    """Aggregate stable-scenario false down alarm counts."""
    false_downs = [
        result["scenarios"]["stable"]["cusum"]["false_down_alarms"]
        for result in seed_results
    ]
    mean_value, std_value = _mean_and_std(false_downs)
    return {
        "false_down_alarms": {
            "mean": mean_value,
            "std": std_value,
            "total": sum(false_downs),
            "by_seed": tuple(false_downs),
            "by_gateway": {
                gateway_id: sum(
                    result["scenarios"]["stable"]["cusum"][
                        "down_by_gateway"
                    ][gateway_id]
                    for result in seed_results
                )
                for gateway_id in GATEWAY_IDS
            },
        },
        "up_alarms_total": sum(
            result["scenarios"]["stable"]["cusum"]["up_alarms"]
            for result in seed_results
        ),
    }


def _aggregate_disruption_cusum(seed_results, payment_count):
    """Aggregate disruption detection delay and misses per event."""
    events = []
    for event_index, (
        label,
        gateway_id,
        start_fraction,
        end_fraction,
    ) in enumerate(DISRUPTION_EVENTS):
        delays = []
        missed = 0
        for result in seed_results:
            event = result["scenarios"]["disruption"]["cusum"][
                "detection"
            ][event_index]
            if event["missed"]:
                missed += 1
            else:
                delays.append(event["delay"])
        start = int(round(start_fraction * payment_count))
        end = (
            payment_count
            if end_fraction is None
            else int(round(end_fraction * payment_count))
        )
        events.append(
            {
                "label": label,
                "gateway_id": gateway_id,
                "window": _event_window(start_fraction, end_fraction),
                "start": start,
                "end": end,
                "detected": len(delays),
                "missed": missed,
                "seeds": len(seed_results),
                "mean_delay": _mean(delays),
                "delays": tuple(delays),
            }
        )

    all_delays = [
        result["scenarios"]["disruption"]["cusum"]["detection"][
            event_index
        ]["delay"]
        for result in seed_results
        for event_index in range(len(DISRUPTION_EVENTS))
        if not result["scenarios"]["disruption"]["cusum"]["detection"][
            event_index
        ]["missed"]
    ]
    total_missed = sum(event["missed"] for event in events)
    total_events = len(seed_results) * len(DISRUPTION_EVENTS)
    return {
        "events": events,
        "total_events": total_events,
        "detected": total_events - total_missed,
        "missed": total_missed,
        "mean_delay": _mean(all_delays),
        "down_alarms_total": sum(
            result["scenarios"]["disruption"]["cusum"]["down_alarms"]
            for result in seed_results
        ),
        "up_alarms_total": sum(
            result["scenarios"]["disruption"]["cusum"]["up_alarms"]
            for result in seed_results
        ),
    }


def _aggregate(seed_results, seeds, payment_count):
    """Aggregate per-seed results into means, stds, pairs and CUSUM stats."""
    scenarios = {}
    for scenario_name in SCENARIO_NAMES:
        routers = {}
        for label in ROUTER_LABELS:
            entries = [
                result["scenarios"][scenario_name]["routers"][label]
                for result in seed_results
            ]
            router_summary = {
                key: _mean_and_std([entry[key] for entry in entries])
                for key in SUMMARY_METRICS
            }
            router_summary["gateway_share"] = {
                gateway_id: _mean(
                    [entry["gateway_share"][gateway_id] for entry in entries]
                )
                for gateway_id in GATEWAY_IDS
            }
            routers[label] = router_summary

        scenario_summary = {
            "routers": routers,
            "paired": _paired_rows(seed_results, scenario_name),
        }
        if scenario_name == "stable":
            scenario_summary["cusum"] = _aggregate_stable_cusum(seed_results)
        else:
            scenario_summary["cusum"] = _aggregate_disruption_cusum(
                seed_results, payment_count
            )
        scenarios[scenario_name] = scenario_summary

    return {
        "seeds": tuple(seeds),
        "settings": {
            "drift": CUSUM_DRIFT,
            "threshold": CUSUM_THRESHOLD,
            "reset_mode": CUSUM_RESET_MODE,
        },
        "scenarios": scenarios,
    }


def run_benchmark(
    seeds=EVALUATION_SEEDS,
    training_count=TRAINING_COUNT,
    payment_count=PAYMENT_COUNT,
    workers=1,
):
    """Train once per seed and return the CUSUM benchmark summary."""
    seed_list = tuple(seeds)
    if not seed_list:
        raise ValueError("At least one evaluation seed is required.")
    if (
        isinstance(workers, bool)
        or not isinstance(workers, int)
        or workers < 1
    ):
        raise ValueError("workers must be a positive integer.")

    if workers == 1 or len(seed_list) == 1:
        seed_results = [
            _run_seed(seed, training_count, payment_count)
            for seed in seed_list
        ]
    else:
        with ProcessPoolExecutor(
            max_workers=min(workers, len(seed_list))
        ) as executor:
            seed_results = list(
                executor.map(
                    _run_seed,
                    seed_list,
                    [training_count] * len(seed_list),
                    [payment_count] * len(seed_list),
                )
            )
    return _aggregate(seed_results, seed_list, payment_count)


def _percent(value):
    """Format a 0-1 ratio as a percentage with one decimal, or n/a."""
    return "n/a" if value is None else f"{value * 100:.1f}%"


def _mean_std_cell(pair):
    """Format a (mean, std) ratio pair as percentages, or n/a."""
    if pair is None:
        return "n/a"
    mean_value, std_value = pair
    if mean_value is None:
        return "n/a"
    std_value = 0.0 if std_value is None else std_value
    return f"{mean_value * 100:.2f}% +/- {std_value * 100:.2f}%"


_MULTISEED_COLUMNS = (
    ("full_success", "full success", 22),
    ("full_controllable", "full controllable", 22),
    ("early_success", "first 500 success", 22),
    ("early_controllable", "first 500 controllable", 24),
)


def format_multiseed_table(summary):
    """Return mean and standard deviation rows with the full router labels."""
    label_width = max(
        [len("router")] + [len(label) for label in summary]
    )
    header = f"{'router':<{label_width}}" + "".join(
        f"{title:>{width}}" for _, title, width in _MULTISEED_COLUMNS
    )
    lines = [header]
    for label, metrics in summary.items():
        row = f"{label:<{label_width}}"
        for key, _, width in _MULTISEED_COLUMNS:
            row += f"{_mean_std_cell(metrics.get(key)):>{width}}"
        lines.append(row)
    return "\n".join(lines)


def format_mean_gateway_share(shares):
    """Return mean gateway shares per router as percentages."""
    label_width = max(
        [len("router")] + [len(label) for label in shares]
    )
    gateway_ids = sorted(
        {
            gateway_id
            for by_gateway in shares.values()
            for gateway_id in by_gateway
        }
    )
    header = f"{'router':<{label_width}}" + "".join(
        f"{gateway_id:>10}" for gateway_id in gateway_ids
    )
    lines = [header]
    for label, by_gateway in shares.items():
        lines.append(
            f"{label:<{label_width}}"
            + "".join(
                f"{_percent(by_gateway.get(gateway_id)):>10}"
                for gateway_id in gateway_ids
            )
        )
    return "\n".join(lines)


def _signed_percent(value):
    """Format a 0-1 difference as a signed percentage, or n/a."""
    return "n/a" if value is None else f"{value * 100:+.2f}%"


def format_paired_differences(rows):
    """Return paired per-seed mean differences and win counts."""
    label_width = max(
        [len("comparison")] + [len(row["label"]) for row in rows]
    ) + 2
    header = (
        f"{'comparison':<{label_width}}{'window':<12}"
        f"{'controllable diff':>18}{'controllable won':>18}"
        f"{'success diff':>14}{'success won':>14}"
    )
    lines = [header]
    for row in rows:
        seeds = row.get("seeds", 0)
        controllable_won = f"{row.get('controllable_wins', 0)}/{seeds}"
        success_won = f"{row.get('success_wins', 0)}/{seeds}"
        lines.append(
            f"{row['label']:<{label_width}}"
            f"{row['window']:<12}"
            f"{_signed_percent(row.get('controllable_difference')):>18}"
            f"{controllable_won:>18}"
            f"{_signed_percent(row.get('success_difference')):>14}"
            f"{success_won:>14}"
        )
    return "\n".join(lines)


def format_cusum_settings(settings):
    """Return one line stating the chosen CUSUM settings."""
    return (
        f"Chosen CUSUM settings: drift={settings['drift']:g}, "
        f"threshold={settings['threshold']:g}, "
        f"reset_mode={settings['reset_mode']}"
    )


def format_stable_cusum(cusum, seeds):
    """Return the stable-scenario false down alarm report."""
    stats = cusum["false_down_alarms"]
    per_seed = ", ".join(
        f"{seed}: {count}"
        for seed, count in zip(seeds, stats["by_seed"])
    )
    per_gateway = ", ".join(
        f"{gateway_id}: {stats['by_gateway'][gateway_id]}"
        for gateway_id in GATEWAY_IDS
    )
    return "\n".join(
        [
            'CUSUM false "down" alarms in stable:',
            f"  per run mean={stats['mean']:.2f}, "
            f"std={stats['std']:.2f}, total={stats['total']} "
            f"across {len(seeds)} runs",
            f"  per seed: {per_seed}",
            f"  per gateway: {per_gateway}",
        ]
    )


def format_disruption_cusum(cusum, seeds):
    """Return the disruption detection delay and misses report."""
    header = (
        f"  {'event':<22}{'gateway':>8}{'window':>10}"
        f"{'payments':>14}{'detected':>10}{'missed':>8}{'mean delay':>13}"
    )
    lines = [
        "CUSUM detection in disruption:",
        header,
    ]
    for event in cusum["events"]:
        detected = f"{event['detected']}/{len(seeds)}"
        delay = (
            "n/a"
            if event["mean_delay"] is None
            else f"{event['mean_delay']:.2f}"
        )
        lines.append(
            f"  {event['label']:<22}{event['gateway_id']:>8}"
            f"{event['window']:>10}"
            f"{event['start']:>6}-{event['end'] - 1:<7}"
            f"{detected:>10}{event['missed']:>8}{delay:>13}"
        )
    total_delay = (
        "n/a"
        if cusum["mean_delay"] is None
        else f"{cusum['mean_delay']:.2f}"
    )
    lines.append(
        f"  total: detected={cusum['detected']}/{cusum['total_events']}, "
        f"missed={cusum['missed']}, mean delay={total_delay} payments"
    )
    lines.append(
        "  delay = payments from event onset to the first matching "
        '"down" alarm inside the window; missed = no such alarm.'
    )
    return "\n".join(lines)


def main(
    seeds=EVALUATION_SEEDS,
    training_count=TRAINING_COUNT,
    payment_count=PAYMENT_COUNT,
    workers=1,
):
    """Print the multi-seed CUSUM benchmark and return the summary."""
    seed_list = tuple(seeds)
    print(
        f"CUSUM benchmark - {len(seed_list)} seeds, "
        f"{payment_count} payments per run"
    )
    print(
        "Evaluation seeds: "
        + ", ".join(str(seed) for seed in seed_list)
    )
    print(
        f"Chosen CUSUM settings: drift={CUSUM_DRIFT:g}, "
        f"threshold={CUSUM_THRESHOLD:g}, "
        f"reset_mode={CUSUM_RESET_MODE}"
    )
    print(
        "Every router sees the same bank-aware payments and gateway "
        "behaviour per seed,"
    )
    print("each in its own fresh world. The ML model is trained once per seed.")

    summary = run_benchmark(
        seeds=seed_list,
        training_count=training_count,
        payment_count=payment_count,
        workers=workers,
    )

    for scenario_name in SCENARIO_NAMES:
        scenario_summary = summary["scenarios"][scenario_name]
        print()
        print(f"Scenario: {scenario_name}")
        print(
            format_context_effects(DEFAULT_CONTEXT_EFFECTS is not None)
        )
        print()
        print("Mean and standard deviation across seeds:")
        print(format_multiseed_table(scenario_summary["routers"]))
        print()
        print("Mean gateway share of routed payments:")
        print(
            format_mean_gateway_share(
                {
                    label: router_summary["gateway_share"]
                    for label, router_summary in scenario_summary[
                        "routers"
                    ].items()
                }
            )
        )
        print()
        print("Paired comparisons:")
        print(format_paired_differences(scenario_summary["paired"]))
        print()
        if scenario_name == "stable":
            print(
                format_stable_cusum(
                    scenario_summary["cusum"], summary["seeds"]
                )
            )
        else:
            print(
                format_disruption_cusum(
                    scenario_summary["cusum"], summary["seeds"]
                )
            )
    return summary


if __name__ == "__main__":
    main(
        workers=max(
            1,
            min(len(EVALUATION_SEEDS), os.cpu_count() or 1),
        )
    )
