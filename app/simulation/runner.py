"""Helpers for driving the simulation forward in time."""


def advance_and_resolve(clock, simulators, seconds):
    """Advance the clock, then resolve due payments on each simulator.

    Returns a list of resolved payment results across all simulators.
    """
    clock.advance(seconds=seconds)
    resolved = []
    for simulator in simulators:
        resolved.extend(simulator.resolve_due_payments())
    return resolved


def run_payments(simulator, payments, tick_seconds, clock):
    """Process payments in order while advancing the clock between them.

    payments is a list of (payment_method, amount) tuples. Before each payment
    after the first, the clock advances by tick_seconds and due payments are
    resolved.

    Returns a list of entries in the order they are produced. Each entry is a
    payment result dictionary: either an immediate result from
    process_payment or a resolved result from resolve_due_payments.
    """
    entries = []
    for index, (payment_method, amount) in enumerate(payments):
        if index > 0:
            entries.extend(advance_and_resolve(clock, [simulator], tick_seconds))
        entries.append(simulator.process_payment(payment_method, amount))
    return entries
