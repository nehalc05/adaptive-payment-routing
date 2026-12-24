"""Train the ML predictor and benchmark it against the baselines."""

from app.evaluation.evaluator import compare_routers
from app.evaluation.metrics import summarize
from app.evaluation.payments import generate_payments
from app.evaluation.report import (
    format_comparison,
    format_context_effects,
    format_gateway_share,
    format_model_comparison,
    format_reliability_table,
)
from app.evaluation.scenarios import SCENARIOS
from app.ml.predictor import SuccessPredictor
from app.ml.train import train_predictor_bundle
from app.routing.ml_router import make_ml_router_factory
from app.routing.registry import BASELINE_ROUTERS
from app.simulation.context import DEFAULT_CONTEXT_EFFECTS
from config.simulation_config import SEED

EARLY_PAYMENT_COUNT = 500


def main(training_count=20000, payment_count=2000):
    """Print the model report and the four-router comparison tables."""
    print("Training the success predictor (this may take a moment)...")
    bundle = train_predictor_bundle(training_count=training_count)
    predictor = SuccessPredictor(bundle["model"], bundle["importances"])

    print()
    print(format_model_comparison(bundle))
    print()
    print(format_reliability_table(bundle["reliability"]))
    print()
    print("Top feature importances:")
    for item in bundle["importances"][:8]:
        print(f"  {item['feature']:<40} {item['importance']:+.4f}")

    # The same payments for every router and every scenario.
    payments = generate_payments(payment_count, seed=SEED, with_banks=True)
    factories = dict(BASELINE_ROUTERS)
    factories["ml_only"] = make_ml_router_factory(predictor)

    print()
    print("ml_only is a fixed estimate trained offline: it does not adapt.")

    for name, scenario in SCENARIOS.items():
        runs = compare_routers(
            factories,
            payments,
            seed=SEED,
            scenario=scenario,
            context_effects=DEFAULT_CONTEXT_EFFECTS,
        )
        print()
        print(f"Scenario: {name}")
        context_effects = next(iter(runs.values()))["context_effects"]
        print(format_context_effects(context_effects))
        print(format_comparison(runs))

        early_runs = {
            label: {
                "records": run["records"][:EARLY_PAYMENT_COUNT],
                "metrics": summarize(run["records"][:EARLY_PAYMENT_COUNT]),
                "context_effects": run["context_effects"],
            }
            for label, run in runs.items()
        }
        print()
        print(f"First {EARLY_PAYMENT_COUNT} payments:")
        print(format_comparison(early_runs))

        print()
        print(format_gateway_share(runs))


if __name__ == "__main__":
    main()
