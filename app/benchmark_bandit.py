"""Multi-seed benchmark comparing the Thompson Sampling routers."""

from statistics import mean, pstdev

from app.evaluation.evaluator import compare_routers
from app.evaluation.metrics import summarize
from app.evaluation.payments import generate_payments
from app.evaluation.report import (
    format_context_effects,
    format_mean_gateway_share,
    format_multiseed_table,
    format_paired_differences,
)
from app.evaluation.scenarios import SCENARIOS
from app.ml.predictor import SuccessPredictor
from app.ml.train import train_predictor_bundle
from app.routing.ml_router import make_ml_router_factory
from app.routing.registry import BASELINE_ROUTERS
from app.routing.thompson_router import ThompsonRouter
from app.simulation.context import DEFAULT_CONTEXT_EFFECTS
from app.simulation.seeds import derive_seed
from config.context_config import GATEWAY_IDS

EVALUATION_SEEDS = tuple(range(42, 52))
PAYMENT_COUNT = 2000
EARLY_PAYMENT_COUNT = 500
TRAINING_COUNT = 20000

ROUTER_LABELS = (
    "random",
    "round_robin",
    "static_rules",
    "ml_only",
    "bandit_only",
    "ml_bandit",
)
SUMMARY_METRICS = (
    "full_success",
    "full_controllable",
    "early_success",
    "early_controllable",
)

# (comparison label, window label, left router, right router, metric prefix)
PAIRED_SPECS = (
    ("ml_bandit - ml_only", "full run", "ml_bandit", "ml_only", "full"),
    ("ml_bandit - ml_only", "first 500", "ml_bandit", "ml_only", "early"),
    ("ml_bandit - bandit_only", "full run", "ml_bandit", "bandit_only", "full"),
    (
        "ml_bandit - bandit_only",
        "first 500",
        "ml_bandit",
        "bandit_only",
        "early",
    ),
)


def training_seed_for(seed):
    """Derive the training seed for an evaluation seed like benchmark_ml."""
    return derive_seed(seed, "ml_training")


def make_router_factories(predictor):
    """Return fresh-router factories for all six benchmark routers."""
    factories = dict(BASELINE_ROUTERS)
    factories["ml_only"] = make_ml_router_factory(predictor)
    factories["bandit_only"] = lambda gateways, router_seed: ThompsonRouter(
        gateways, "bandit_only", router_seed
    )
    factories["ml_bandit"] = lambda gateways, router_seed: ThompsonRouter(
        gateways, "ml_bandit", router_seed, predictor=predictor
    )
    return factories


def _evaluate_seed(seed, predictor, payment_count):
    """Run every router on both scenarios for one evaluation seed."""
    payments = generate_payments(payment_count, seed=seed, with_banks=True)
    factories = make_router_factories(predictor)
    by_scenario = {}
    for scenario_name, scenario in SCENARIOS.items():
        runs = compare_routers(
            factories,
            payments,
            seed=seed,
            scenario=scenario,
            context_effects=DEFAULT_CONTEXT_EFFECTS,
        )
        scenario_metrics = {}
        for label, run in runs.items():
            full = run["metrics"]
            early = summarize(run["records"][:EARLY_PAYMENT_COUNT])
            routed = full["routed"]
            scenario_metrics[label] = {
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
        by_scenario[scenario_name] = scenario_metrics
    return by_scenario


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


def _paired_rows(per_seed, scenario_name):
    """Build paired difference rows for one scenario across seeds."""
    rows = []
    for label, window, left, right, prefix in PAIRED_SPECS:
        success_pairs = []
        controllable_pairs = []
        for seed_result in per_seed:
            left_metrics = seed_result[scenario_name].get(left)
            right_metrics = seed_result[scenario_name].get(right)
            if left_metrics is None or right_metrics is None:
                continue

            left_success = left_metrics[f"{prefix}_success"]
            right_success = right_metrics[f"{prefix}_success"]
            if left_success is not None and right_success is not None:
                success_pairs.append((left_success, right_success))

            left_controllable = left_metrics[f"{prefix}_controllable"]
            right_controllable = right_metrics[f"{prefix}_controllable"]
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
                "success_wins": sum(1 for a, b in success_pairs if a > b),
                "seeds": len(per_seed),
            }
        )
    return rows


def _summarize_seeds(per_seed):
    """Aggregate per-seed metrics into means, stds and paired differences."""
    summary = {}
    for scenario_name in SCENARIOS:
        routers = {}
        for label in ROUTER_LABELS:
            entries = [
                seed_result[scenario_name][label] for seed_result in per_seed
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
        summary[scenario_name] = {
            "routers": routers,
            "paired": _paired_rows(per_seed, scenario_name),
        }
    return summary


def run_benchmark(
    seeds=EVALUATION_SEEDS,
    training_count=TRAINING_COUNT,
    payment_count=PAYMENT_COUNT,
):
    """Train once per seed and return aggregated results for each scenario."""
    per_seed = []
    for seed in seeds:
        bundle = train_predictor_bundle(
            seed=training_seed_for(seed), training_count=training_count
        )
        predictor = SuccessPredictor(bundle["model"], bundle["importances"])
        per_seed.append(_evaluate_seed(seed, predictor, payment_count))
    return _summarize_seeds(per_seed)


def main(
    seeds=EVALUATION_SEEDS,
    training_count=TRAINING_COUNT,
    payment_count=PAYMENT_COUNT,
):
    """Print the multi-seed tables for every scenario."""
    seed_list = tuple(seeds)
    print(
        f"Bandit benchmark - {len(seed_list)} seeds, "
        f"{payment_count} payments per run"
    )
    print(
        "Evaluation seeds: "
        + ", ".join(str(seed) for seed in seed_list)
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
    )

    for scenario_name in SCENARIOS:
        scenario_summary = summary[scenario_name]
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


if __name__ == "__main__":
    main()
