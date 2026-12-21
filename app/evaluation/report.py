"""Text reports for the benchmark."""


def _percent(value):
    """Format a 0-1 ratio as a percentage with one decimal."""
    return "n/a" if value is None else f"{value * 100:.1f}%"


def _number(value, digits=1):
    """Format a number with a fixed number of decimals, or n/a."""
    return "n/a" if value is None else f"{value:.{digits}f}"


def format_comparison(runs):
    """Return a text table comparing router metrics.

    runs maps a label to the result of run_evaluation().
    """
    header = (
        f"{'router':<12}{'success':>10}{'controllable':>14}"
        f"{'fees':>10}{'avg ms':>10}{'p95 ms':>10}{'timeouts':>10}"
    )
    lines = [header]
    for label, run in runs.items():
        metrics = run["metrics"]
        lines.append(
            f"{label:<12}"
            f"{_percent(metrics['success_rate']):>10}"
            f"{_percent(metrics['controllable_success_rate']):>14}"
            f"{metrics['total_fees']:>10.2f}"
            f"{_number(metrics['average_latency_ms']):>10}"
            f"{_number(metrics['p95_latency_ms']):>10}"
            f"{metrics['timeouts']:>10}"
        )
    return "\n".join(lines)


def format_gateway_share(runs):
    """Return a table of routed payments per gateway for each router."""
    gateway_ids = sorted(
        {
            gateway_id
            for run in runs.values()
            for gateway_id in run["metrics"]["gateway_share"]
        }
    )
    header = f"{'router':<12}" + "".join(
        f"{gateway_id:>10}" for gateway_id in gateway_ids
    )
    lines = [header]
    for label, run in runs.items():
        share = run["metrics"]["gateway_share"]
        lines.append(
            f"{label:<12}"
            + "".join(f"{share.get(gateway_id, 0):>10}" for gateway_id in gateway_ids)
        )
    return "\n".join(lines)
