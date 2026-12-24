"""Tune Thompson Sampling hyperparameters on separate validation seeds."""

from statistics import mean

from app.benchmark_bandit import EARLY_PAYMENT_COUNT, training_seed_for
from app.evaluation.evaluator import run_evaluation
from app.evaluation.metrics import summarize
from app.evaluation.payments import generate_payments
from app.evaluation.scenarios import SCENARIOS
from app.ml.predictor import SuccessPredictor
from app.ml.train import train_predictor_bundle
from app.routing.thompson_router import ThompsonRouter
from app.simulation.context import DEFAULT_CONTEXT_EFFECTS

VALIDATION_SEEDS = tuple(range(1000, 1005))
PRIOR_STRENGTHS = (10, 20, 50)
DISCOUNTS = (0.99, 0.995, 0.999)
PAYMENT_COUNT = 2000
TRAINING_COUNT = 20000


def _mean(values):
    """Return the mean of the non-None values, or None if there are none."""
    usable = [value for value in values if value is not None]
    return mean(usable) if usable else None


def _router_factory(predictor, prior_strength, discount):
    """Return a fresh ml_bandit router factory for one grid point."""

    def factory(gateways, router_seed):
        return ThompsonRouter(
            gateways,
            "ml_bandit",
            router_seed,
            predictor=predictor,
            prior_strength=prior_strength,
            discount=discount,
        )

    return factory


def run_tuning(
    seeds=VALIDATION_SEEDS,
    training_count=TRAINING_COUNT,
    payment_count=PAYMENT_COUNT,
):
    """Run every grid combination on every seed and return sorted rows."""
    seeds = tuple(seeds)
    values = {
        (prior_strength, discount): {
            scenario_name: {"full": [], "first_500": []}
            for scenario_name in SCENARIOS
        }
        for prior_strength in PRIOR_STRENGTHS
        for discount in DISCOUNTS
    }

    for seed in seeds:
        bundle = train_predictor_bundle(
            seed=training_seed_for(seed), training_count=training_count
        )
        predictor = SuccessPredictor(bundle["model"], bundle["importances"])
        payments = generate_payments(payment_count, seed=seed, with_banks=True)

        for prior_strength in PRIOR_STRENGTHS:
            for discount in DISCOUNTS:
                factory = _router_factory(
                    predictor, prior_strength, discount
                )
                for scenario_name, scenario in SCENARIOS.items():
                    run = run_evaluation(
                        factory,
                        payments,
                        seed=seed,
                        scenario=scenario,
                        context_effects=DEFAULT_CONTEXT_EFFECTS,
                    )
                    early = summarize(run["records"][:EARLY_PAYMENT_COUNT])
                    bucket = values[(prior_strength, discount)][
                        scenario_name
                    ]
                    bucket["full"].append(
                        run["metrics"]["controllable_success_rate"]
                    )
                    bucket["first_500"].append(
                        early["controllable_success_rate"]
                    )

    rows = []
    for prior_strength in PRIOR_STRENGTHS:
        for discount in DISCOUNTS:
            bucket = values[(prior_strength, discount)]
            stable_full = _mean(bucket["stable"]["full"])
            disruption_full = _mean(bucket["disruption"]["full"])
            if stable_full is None or disruption_full is None:
                average_full = None
            else:
                average_full = (stable_full + disruption_full) / 2
            rows.append(
                {
                    "prior_strength": prior_strength,
                    "discount": discount,
                    "stable_full": stable_full,
                    "disruption_full": disruption_full,
                    "average_full": average_full,
                    "stable_first_500": _mean(
                        bucket["stable"]["first_500"]
                    ),
                    "disruption_first_500": _mean(
                        bucket["disruption"]["first_500"]
                    ),
                }
            )

    rows.sort(
        key=lambda row: (
            row["average_full"] is None,
            -(row["average_full"] or 0.0),
            row["prior_strength"],
            row["discount"],
        )
    )
    return rows


def _format_ratio(value):
    """Format a 0-1 ratio as a percentage, or n/a."""
    return "n/a" if value is None else f"{value * 100:.2f}%"


def format_tuning_table(rows):
    """Return the tuning grid as a text table, in the given row order."""
    header = (
        f"{'prior':>6}{'discount':>10}"
        f"{'stable full':>14}{'disruption full':>17}"
        f"{'average full':>15}{'stable first 500':>19}"
        f"{'disruption first 500':>22}"
    )
    lines = [header]
    for row in rows:
        lines.append(
            f"{row['prior_strength']:>6}{str(row['discount']):>10}"
            f"{_format_ratio(row['stable_full']):>14}"
            f"{_format_ratio(row['disruption_full']):>17}"
            f"{_format_ratio(row['average_full']):>15}"
            f"{_format_ratio(row['stable_first_500']):>19}"
            f"{_format_ratio(row['disruption_first_500']):>22}"
        )
    return "\n".join(lines)


def main(
    seeds=VALIDATION_SEEDS,
    training_count=TRAINING_COUNT,
    payment_count=PAYMENT_COUNT,
):
    """Print the tuning grid sorted by mean full-run controllable success."""
    seed_list = tuple(seeds)
    print(
        f"Bandit tuning - {len(seed_list)} validation seeds, "
        f"{payment_count} payments per run"
    )
    print(
        "Validation seeds: "
        + ", ".join(str(seed) for seed in seed_list)
    )
    print("Mode: ml_bandit; context effects enabled")
    print(
        "Values are mean controllable success across seeds; "
        "sorted by average full-run controllable success."
    )

    rows = run_tuning(
        seeds=seed_list,
        training_count=training_count,
        payment_count=payment_count,
    )
    print()
    print(format_tuning_table(rows))
    return rows


if __name__ == "__main__":
    main()
