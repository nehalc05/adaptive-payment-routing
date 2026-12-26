"""Tune CUSUM drift and threshold on validation seeds.

The grid is advisory. This module does not change config/cusum_config.py.
The no-CUSUM baseline uses the same training, payments and scenarios as
every CUSUM combination.
"""

import os
from concurrent.futures import ProcessPoolExecutor
from statistics import mean

from app.benchmark_bandit import EARLY_PAYMENT_COUNT, training_seed_for
from app.evaluation.evaluator import run_evaluation
from app.evaluation.metrics import summarize
from app.evaluation.payments import generate_payments
from app.evaluation.scenarios import SCENARIOS
from app.ml.predictor import SuccessPredictor
from app.ml.train import train_predictor_bundle
from app.routing.cusum_detector import CusumDetector
from app.routing.thompson_router import ThompsonRouter
from app.simulation.context import DEFAULT_CONTEXT_EFFECTS


VALIDATION_SEEDS = tuple(range(1000, 1005))
DRIFTS = (0.02, 0.05, 0.10)
THRESHOLDS = (3, 4, 6)
RESET_MODES = ("plain", "replay")
PAYMENT_COUNT = 2000
TRAINING_COUNT = 20000
MAX_STABLE_LOSS = 0.0025  # 0.25 percentage points.

# (label, gateway_id, start fraction, end fraction or None)
DISRUPTION_EVENTS = (
    ("GW_B outage", "GW_B", 0.20, 0.40),
    ("GW_A degradation", "GW_A", 0.40, None),
    ("GW_E timeout outage", "GW_E", 0.70, 0.80),
)


def _mean(values):
    """Return the mean of the values, or None if there are none."""
    values = list(values)
    return mean(values) if values else None


def _run_evaluation_for_seed(
    seed,
    payments,
    predictor,
    scenario_name,
    drift=None,
    threshold=None,
    reset_mode="plain",
):
    """Run one router on one scenario and return metrics, records and alarms."""
    routers = []

    def factory(gateways, router_seed):
        detector = None
        if drift is not None:
            detector = CusumDetector(drift=drift, threshold=threshold)
        router = ThompsonRouter(
            gateways,
            "ml_bandit",
            router_seed,
            predictor=predictor,
            cusum_detector=detector,
            reset_mode=reset_mode,
        )
        routers.append(router)
        return router

    run = run_evaluation(
        factory,
        payments,
        seed=seed,
        scenario=SCENARIOS[scenario_name],
        context_effects=DEFAULT_CONTEXT_EFFECTS,
    )
    early = summarize(run["records"][:EARLY_PAYMENT_COUNT])
    return {
        "full": run["metrics"]["controllable_success_rate"],
        "first_500": early["controllable_success_rate"],
        "records": run["records"],
        "alarms": routers[0].get_alarms(),
    }


def _detection_stats(alarms, records, payment_count):
    """Measure down-alarm detection delay and misses for scenario events."""
    index_by_payment = {
        record["payment_id"]: index
        for index, record in enumerate(records)
    }
    delays = []
    missed = 0

    for _label, gateway_id, start_fraction, end_fraction in DISRUPTION_EVENTS:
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

        if first_index is None:
            missed += 1
        else:
            delays.append(first_index - start)

    return {
        "delays": tuple(delays),
        "delay": _mean(delays),
        "missed": missed,
        "events": len(DISRUPTION_EVENTS),
    }


def _run_seed(seed, training_count, payment_count):
    """Train once for one seed and run baseline plus the whole grid."""
    bundle = train_predictor_bundle(
        seed=training_seed_for(seed), training_count=training_count
    )
    predictor = SuccessPredictor(bundle["model"], bundle["importances"])
    payments = generate_payments(
        payment_count, seed=seed, with_banks=True
    )

    baseline = {}
    for scenario_name in ("stable", "disruption"):
        result = _run_evaluation_for_seed(
            seed, payments, predictor, scenario_name
        )
        baseline[scenario_name] = {
            "full": result["full"],
            "first_500": result["first_500"],
        }

    runs = []
    for drift in DRIFTS:
        for threshold in THRESHOLDS:
            for reset_mode in RESET_MODES:
                stable = _run_evaluation_for_seed(
                    seed,
                    payments,
                    predictor,
                    "stable",
                    drift=drift,
                    threshold=threshold,
                    reset_mode=reset_mode,
                )
                disruption = _run_evaluation_for_seed(
                    seed,
                    payments,
                    predictor,
                    "disruption",
                    drift=drift,
                    threshold=threshold,
                    reset_mode=reset_mode,
                )
                stable_down = sum(
                    1
                    for alarm in stable["alarms"]
                    if alarm.direction == "down"
                )
                detection = _detection_stats(
                    disruption["alarms"],
                    disruption["records"],
                    payment_count,
                )
                runs.append(
                    {
                        "drift": drift,
                        "threshold": threshold,
                        "reset_mode": reset_mode,
                        "stable": {
                            "full": stable["full"],
                            "first_500": stable["first_500"],
                            "down_alarms": stable_down,
                        },
                        "disruption": {
                            "full": disruption["full"],
                            "first_500": disruption["first_500"],
                            "delays": detection["delays"],
                            "delay": detection["delay"],
                            "missed": detection["missed"],
                            "events": detection["events"],
                        },
                    }
                )

    return {
        "seed": seed,
        "baseline": baseline,
        "runs": runs,
    }


def _aggregate(seed_results, seeds):
    """Aggregate per-seed runs into baseline and one row per combination."""
    baseline = {
        "stable_full": mean(
            result["baseline"]["stable"]["full"]
            for result in seed_results
        ),
        "stable_first_500": mean(
            result["baseline"]["stable"]["first_500"]
            for result in seed_results
        ),
        "disruption_full": mean(
            result["baseline"]["disruption"]["full"]
            for result in seed_results
        ),
        "disruption_first_500": mean(
            result["baseline"]["disruption"]["first_500"]
            for result in seed_results
        ),
    }

    grouped = {
        (drift, threshold, reset_mode): []
        for drift in DRIFTS
        for threshold in THRESHOLDS
        for reset_mode in RESET_MODES
    }
    for result in seed_results:
        for run in result["runs"]:
            key = (
                run["drift"],
                run["threshold"],
                run["reset_mode"],
            )
            grouped[key].append(run)

    baseline_by_index = {
        "stable_full": [
            result["baseline"]["stable"]["full"]
            for result in seed_results
        ],
        "stable_first_500": [
            result["baseline"]["stable"]["first_500"]
            for result in seed_results
        ],
        "disruption_full": [
            result["baseline"]["disruption"]["full"]
            for result in seed_results
        ],
        "disruption_first_500": [
            result["baseline"]["disruption"]["first_500"]
            for result in seed_results
        ],
    }

    rows = []
    for drift in DRIFTS:
        for threshold in THRESHOLDS:
            for reset_mode in RESET_MODES:
                runs = grouped[(drift, threshold, reset_mode)]
                stable_full_values = [run["stable"]["full"] for run in runs]
                stable_first_values = [
                    run["stable"]["first_500"] for run in runs
                ]
                disruption_full_values = [
                    run["disruption"]["full"] for run in runs
                ]
                disruption_first_values = [
                    run["disruption"]["first_500"] for run in runs
                ]
                delays = [
                    delay
                    for run in runs
                    for delay in run["disruption"]["delays"]
                ]
                down_counts = [
                    run["stable"]["down_alarms"] for run in runs
                ]
                row = {
                    "drift": drift,
                    "threshold": threshold,
                    "reset_mode": reset_mode,
                    "seeds": len(runs),
                    "stable_full": mean(stable_full_values),
                    "stable_first_500": mean(stable_first_values),
                    "disruption_full": mean(disruption_full_values),
                    "disruption_first_500": mean(disruption_first_values),
                    "stable_down_alarms_per_run": mean(down_counts),
                    "stable_down_alarms_total": sum(down_counts),
                    "stable_down_alarms_by_seed": tuple(down_counts),
                    "disruption_delay": _mean(delays),
                    "disruption_missed": sum(
                        run["disruption"]["missed"] for run in runs
                    ),
                    "disruption_events": sum(
                        run["disruption"]["events"] for run in runs
                    ),
                }
                for name, values in (
                    ("stable_full", stable_full_values),
                    ("stable_first_500", stable_first_values),
                    ("disruption_full", disruption_full_values),
                    ("disruption_first_500", disruption_first_values),
                ):
                    pairs = list(zip(values, baseline_by_index[name]))
                    row[f"{name}_diff"] = mean(
                        left - right for left, right in pairs
                    )
                    row[f"{name}_wins"] = sum(
                        1 for left, right in pairs if left > right
                    )
                rows.append(row)

    return baseline, rows


def _select(rows):
    """Pick the best disruption row that keeps stable success within loss."""
    qualified = [
        row
        for row in rows
        if row["stable_full_diff"] is not None
        and row["stable_full_diff"] >= -MAX_STABLE_LOSS
    ]
    if not qualified:
        return None
    qualified.sort(
        key=lambda row: (
            -(row["disruption_full"] if row["disruption_full"] is not None else -1.0),
            -(row["stable_full"] if row["stable_full"] is not None else -1.0),
            row["drift"],
            row["threshold"],
            row["reset_mode"],
        )
    )
    return qualified[0]


def run_tuning(
    seeds=VALIDATION_SEEDS,
    training_count=TRAINING_COUNT,
    payment_count=PAYMENT_COUNT,
    workers=1,
):
    """Run the grid and return baseline, rows and the suggested combination."""
    seed_list = tuple(seeds)
    if not seed_list:
        raise ValueError("At least one validation seed is required.")
    if not set(seed_list).issubset(VALIDATION_SEEDS):
        raise ValueError(
            "Only validation seeds 1000-1004 may be used."
        )
    if isinstance(workers, bool) or not isinstance(workers, int) or workers < 1:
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

    baseline, rows = _aggregate(seed_results, seed_list)
    selection = _select(rows)
    return {
        "seeds": seed_list,
        "baseline": baseline,
        "rows": rows,
        "selection": selection,
    }


def _format_rate(value):
    """Format a 0-1 ratio as a percentage, or n/a."""
    return "n/a" if value is None else f"{value * 100:.2f}%"


def _format_delta(value):
    """Format a 0-1 difference as signed percentage points."""
    return "n/a" if value is None else f"{value * 100:+.2f} pp"


def _format_paired(row, metric):
    """Format one paired difference with strict-win seed count."""
    wins = row.get(f"{metric}_wins", 0)
    return f"{_format_delta(row.get(f'{metric}_diff'))} ({wins}/{row['seeds']})"


def format_baseline(baseline):
    """Return one line describing the no-CUSUM baseline metrics."""
    return (
        "No-CUSUM baseline: "
        f"stable full={_format_rate(baseline['stable_full'])}, "
        f"stable first 500={_format_rate(baseline['stable_first_500'])}, "
        f"disruption full={_format_rate(baseline['disruption_full'])}, "
        f"disruption first 500="
        f"{_format_rate(baseline['disruption_first_500'])}"
    )


def format_grid_table(rows):
    """Return one row per combination with success and CUSUM diagnostics."""
    header = (
        f"{'drift':>7}{'thresh':>8}{'reset':>8}"
        f"{'stable full':>13}{'stable 500':>13}"
        f"{'disrupt full':>14}{'disrupt 500':>13}"
        f"{'down/run':>11}{'delay':>9}{'missed':>9}"
    )
    lines = [header]
    for row in rows:
        delay = row["disruption_delay"]
        delay_text = "n/a" if delay is None else f"{delay:.2f}"
        missed = (
            f"{row['disruption_missed']}/"
            f"{row['disruption_events']}"
        )
        lines.append(
            f"{row['drift']:>7.2f}{row['threshold']:>8}"
            f"{row['reset_mode']:>8}"
            f"{_format_rate(row['stable_full']):>13}"
            f"{_format_rate(row['stable_first_500']):>13}"
            f"{_format_rate(row['disruption_full']):>14}"
            f"{_format_rate(row['disruption_first_500']):>13}"
            f"{row['stable_down_alarms_per_run']:>11.2f}"
            f"{delay_text:>9}{missed:>9}"
        )
    return "\n".join(lines)


def format_paired_table(rows):
    """Return paired differences and seed wins against the baseline."""
    header = (
        f"{'drift':>7}{'thresh':>8}{'reset':>8}"
        f"{'stable full':>23}{'stable 500':>23}"
        f"{'disrupt full':>23}{'disrupt 500':>23}"
    )
    lines = [header]
    for row in rows:
        lines.append(
            f"{row['drift']:>7.2f}{row['threshold']:>8}"
            f"{row['reset_mode']:>8}"
            f"{_format_paired(row, 'stable_full'):>23}"
            f"{_format_paired(row, 'stable_first_500'):>23}"
            f"{_format_paired(row, 'disruption_full'):>23}"
            f"{_format_paired(row, 'disruption_first_500'):>23}"
        )
    return "\n".join(lines)


def format_selection(selection):
    """Return a printed summary of the advisory selection."""
    if selection is None:
        return (
            "Selection: no combination qualified "
            f"(stable full loss <= {MAX_STABLE_LOSS * 100:.2f} pp vs baseline)."
        )
    return (
        "Selection: "
        f"drift={selection['drift']:.2f}, "
        f"threshold={selection['threshold']}, "
        f"reset_mode={selection['reset_mode']} "
        f"(disruption full={_format_rate(selection['disruption_full'])}, "
        f"stable full={_format_rate(selection['stable_full'])}, "
        f"stable delta={_format_delta(selection['stable_full_diff'])}, "
        f"disruption delta="
        f"{_format_delta(selection['disruption_full_diff'])})."
    )


def main(
    seeds=VALIDATION_SEEDS,
    training_count=TRAINING_COUNT,
    payment_count=PAYMENT_COUNT,
    workers=1,
):
    """Print the CUSUM tuning report and return the result dictionary."""
    seed_list = tuple(seeds)
    result = run_tuning(
        seeds=seed_list,
        training_count=training_count,
        payment_count=payment_count,
        workers=workers,
    )
    baseline = result["baseline"]
    rows = result["rows"]

    print(
        f"CUSUM tuning - {len(seed_list)} validation seeds, "
        f"{payment_count} payments per run"
    )
    print(
        "Validation seeds: "
        + ", ".join(str(seed) for seed in seed_list)
    )
    print(
        "Mode: ml_bandit; reset_mode plain and replay; "
        "context effects enabled"
    )
    print(format_baseline(baseline))
    print(
        "false down/run = mean down alarms per stable run; "
        "delay = mean payments from disruption onset to first matching "
        "down alarm; missed = events with no matching down alarm."
    )
    event_text = ", ".join(
        f"{label} {start * 100:.0f}%"
        + (f"-{end * 100:.0f}%" if end is not None else "-end")
        for label, _, start, end in DISRUPTION_EVENTS
    )
    print(f"Disruption detection windows: {event_text}.")
    print(
        "Paired differences are combination - baseline per seed; "
        "wins count seeds with a strict improvement."
    )
    print()
    print("Grid results:")
    print(format_grid_table(rows))
    print()
    print("Paired differences vs no-CUSUM baseline:")
    print(format_paired_table(rows))
    print()
    print(format_selection(result["selection"]))
    return result


if __name__ == "__main__":
    main(
        workers=max(
            1,
            min(len(VALIDATION_SEEDS), os.cpu_count() or 1),
        )
    )
