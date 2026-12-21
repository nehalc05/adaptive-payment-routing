"""Historical payment data for the ML predictor."""

import random

from app.evaluation.evaluator import run_evaluation
from app.evaluation.payments import generate_payments
from app.evaluation.scenarios import stable_scenario
from app.gateways.failure_reasons import CUSTOMER
from app.gateways.payment_status import FAILED, SUCCESS
from app.routing.random_router import RandomRouter
from app.simulation.context import DEFAULT_CONTEXT_EFFECTS
from app.simulation.seeds import derive_seed
from config.simulation_config import SEED


# All ML seeds are derived from the base seed but never equal it.
TRAINING_SEED = derive_seed(SEED, "ml_training")
HISTORY_WORLD_SEED = derive_seed(TRAINING_SEED, "history_world")
HISTORY_PAYMENTS_SEED = derive_seed(TRAINING_SEED, "history_payments")


def collect_history(count, seed=TRAINING_SEED):
    """Collect payment records from a logging run.

    A RandomRouter acts as the logging policy, so every eligible gateway gets
    traffic and the history is not biased toward one of them. Context effects
    are on, so bank, hour and amount really matter.
    """
    history_world_seed = derive_seed(seed, "history_world")
    history_payments_seed = derive_seed(seed, "history_payments")

    payments = generate_payments(count, seed=history_payments_seed, with_banks=True)

    run = run_evaluation(
        lambda gateways, router_seed: RandomRouter(gateways, router_seed),
        payments,
        seed=history_world_seed,
        scenario=stable_scenario,
        context_effects=DEFAULT_CONTEXT_EFFECTS,
    )
    return run["records"]


def build_dataset(records):
    """Turn records into training rows.

    One row per record that was routed, finished as SUCCESS or FAILED, and was
    not a customer failure (a customer failure says nothing about the
    gateway). The label means "the gateway did not fail", so the model
    estimates controllable success.
    """
    rows = []
    for record in records:
        if record["gateway_id"] is None:
            continue
        if record["status"] not in (SUCCESS, FAILED):
            continue
        if record["failure_category"] == CUSTOMER:
            continue

        rows.append(
            {
                "payment_method": record["payment_method"],
                "bank": record["bank"],
                "amount": record["amount"],
                "hour": record["hour"],
                "gateway_id": record["gateway_id"],
                "label": 1 if record["status"] == SUCCESS else 0,
            }
        )
    return rows


def split_dataset(rows, seed, fractions=(0.70, 0.15, 0.15)):
    """Shuffle and split rows into train, validation and test.

    The shuffle is deterministic for a given seed.
    """
    if abs(sum(fractions) - 1.0) > 1e-9:
        raise ValueError("fractions must add up to 1.")

    shuffled = list(rows)
    random.Random(derive_seed(seed, "ml_split")).shuffle(shuffled)

    total = len(shuffled)
    train_end = int(total * fractions[0])
    validation_end = train_end + int(total * fractions[1])

    return (
        shuffled[:train_end],
        shuffled[train_end:validation_end],
        shuffled[validation_end:],
    )
