"""The fair evaluation loop.

Every router runs in its own fresh world, on the same payments, under the
same scenario and timing, so differences in the numbers come from the router.
"""

from dataclasses import replace

from app.evaluation.metrics import summarize
from app.gateways.payment_status import PENDING, UNKNOWN
from app.simulation.context import simulated_hour
from app.simulation.seeds import derive_seed
from app.simulation.world import build_world
from config.simulation_config import SEED


DEFAULT_TICK_SECONDS = 2.0
# Long enough to finish both pending (30 s) and timeout (60 s) payments.
DRAIN_SECONDS = 120.0


def _new_record(payment):
    """Build an empty record for one payment."""
    return {
        "payment_id": payment.payment_id,
        "payment_method": payment.payment_method,
        "amount": payment.amount,
        "bank": payment.bank,
        "hour": payment.hour,
        "gateway_id": None,
        "status": None,
        "failure_reason": None,
        "failure_category": None,
        "latency_ms": None,
        "transaction_fee": None,
        "was_unknown": False,
    }


def _handle_resolved(resolved_results, open_records, router):
    """Copy final outcomes into the records they belong to."""
    for result in resolved_results:
        key = (result["gateway_id"], result["transaction_id"])
        record = open_records.pop(key, None)
        if record is None:
            raise RuntimeError(f"Resolved payment has no open record: {key}")

        record["status"] = result["status"]
        record["failure_reason"] = result["failure_reason"]
        record["failure_category"] = result["failure_category"]
        record["transaction_fee"] = result["transaction_fee"]

        # Learning routers see the final outcome too, with the payment id
        # attached so they can match it to the earlier routing decision.
        router.record_result({**result, "payment_id": record["payment_id"]})


def run_evaluation(
    router_factory,
    payments,
    seed=SEED,
    scenario=None,
    tick_seconds=DEFAULT_TICK_SECONDS,
    **world_options,
):
    """Run one router over the payments and return its records and metrics.

    Returns {"router": name, "context_effects": bool, "records": [...],
    "metrics": {...}}.
    """
    if isinstance(tick_seconds, bool) or not isinstance(tick_seconds, (int, float)):
        raise TypeError("tick_seconds must be a number.")
    if tick_seconds <= 0:
        raise ValueError("tick_seconds must be greater than 0.")

    # Keep the caller's list untouched.
    payments = tuple(payments)

    world = build_world(seed=seed, **world_options)
    context_effects = any(
        simulator.context_effects is not None for simulator in world.simulators
    )
    if scenario is not None:
        scenario(world, len(payments) * tick_seconds)

    # The router gets the gateways and NOTHING else.
    router = router_factory(world.gateways, derive_seed(seed, "router"))

    # The benchmark - not the router - owns the simulators.
    simulators_by_gateway_id = {
        simulator.gateway.gateway_id: simulator for simulator in world.simulators
    }

    records = []
    open_records = {}

    for index, payment in enumerate(payments):
        if index > 0:
            resolved = world.advance(seconds=tick_seconds)
            _handle_resolved(resolved, open_records, router)

        # The router sees the simulated hour of the moment the payment is sent.
        payment = replace(payment, hour=simulated_hour(world.clock))

        record = _new_record(payment)
        records.append(record)

        gateway_id = router.choose(payment)
        if gateway_id is None:
            continue  # unroutable: recorded, never sent

        record["gateway_id"] = gateway_id
        result = simulators_by_gateway_id[gateway_id].process_payment(
            payment.payment_method, payment.amount, bank=payment.bank
        )
        record["status"] = result["status"]
        record["failure_reason"] = result["failure_reason"]
        record["failure_category"] = result["failure_category"]
        record["latency_ms"] = result["latency_ms"]
        record["transaction_fee"] = result["transaction_fee"]
        # Include the payment id so learning routers can match the result to
        # the decision they made for this payment.
        router.record_result({**result, "payment_id": payment.payment_id})

        if result["status"] in (PENDING, UNKNOWN):
            open_records[(gateway_id, result["transaction_id"])] = record
            if result["status"] == UNKNOWN:
                record["was_unknown"] = True

    # Drain: finish every open payment so each is counted once, with its
    # final outcome.
    resolved = world.advance(seconds=DRAIN_SECONDS)
    _handle_resolved(resolved, open_records, router)

    return {
        "router": router.name,
        "context_effects": context_effects,
        "records": records,
        "metrics": summarize(records),
    }


def compare_routers(
    router_factories,
    payments,
    seed=SEED,
    scenario=None,
    tick_seconds=DEFAULT_TICK_SECONDS,
    **world_options,
):
    """Run every router on the same inputs, each in a fresh world."""
    return {
        label: run_evaluation(
            factory,
            payments,
            seed=seed,
            scenario=scenario,
            tick_seconds=tick_seconds,
            **world_options,
        )
        for label, factory in router_factories.items()
    }
