"""Run the baseline routers across the scenarios and print the tables."""

from app.evaluation.evaluator import compare_routers
from app.evaluation.payments import generate_payments
from app.evaluation.report import (
    format_comparison,
    format_context_effects,
    format_gateway_share,
)
from app.evaluation.scenarios import SCENARIOS
from app.routing.registry import BASELINE_ROUTERS
from config.simulation_config import SEED

PAYMENT_COUNT = 2000


def main():
    """Print the comparison and gateway-share tables for each scenario."""
    payments = generate_payments(PAYMENT_COUNT, seed=SEED, with_banks=True)

    print(f"Baseline benchmark - {PAYMENT_COUNT} payments, seed {SEED}")
    print("Every router sees the same payments and gateway behaviour,")
    print("each in its own fresh world.")
    print('"controllable" leaves out customer failures.\n')

    for name, scenario in SCENARIOS.items():
        runs = compare_routers(
            BASELINE_ROUTERS, payments, seed=SEED, scenario=scenario
        )
        context_effects = next(iter(runs.values()))["context_effects"]
        print(f"Scenario: {name}")
        print(format_context_effects(context_effects))
        print(format_comparison(runs))
        print()
        print(format_gateway_share(runs))
        print()


if __name__ == "__main__":
    main()
