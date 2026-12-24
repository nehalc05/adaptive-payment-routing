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


def format_context_effects(enabled):
    """Return a one-line label saying whether context effects were enabled."""
    return f"Context effects: {'enabled' if enabled else 'disabled'}"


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


def _metric_row(name, split, scores):
    """Format one row of model metrics."""
    return (
        f"{name:<24}{split:>9}"
        f"{_number(scores['log_loss'], 4):>10}"
        f"{_number(scores['brier'], 4):>8}"
        f"{_number(scores['accuracy'], 4):>10}"
        f"{_number(scores['roc_auc'], 4):>9}"
    )


def format_model_comparison(bundle):
    """Return a text table of validation and test metrics for every model."""
    lines = [f"chosen model: {bundle.get('chosen_model_name', 'n/a')}"]
    lines.append(
        f"{'model':<24}{'split':>9}{'log-loss':>10}{'brier':>8}"
        f"{'accuracy':>10}{'roc auc':>9}"
    )
    for name, scores in bundle.get("comparison", {}).items():
        if name == "references":
            for reference_name, reference_scores in scores.items():
                lines.append(
                    _metric_row(f"ref:{reference_name}", "test", reference_scores["test"])
                )
            continue
        for split in ("validation", "test"):
            if split in scores:
                lines.append(_metric_row(name, split, scores[split]))
    return "\n".join(lines)


def format_reliability_table(table):
    """Return a text table of calibration buckets and the ECE."""
    lines = [f"{'bucket':<10}{'count':>8}{'mean p':>10}{'actual':>10}"]
    for row in table.get("buckets", []):
        lines.append(
            f"{row['bucket']:<10}{row['count']:>8}"
            f"{_number(row['mean_probability'], 3):>10}"
            f"{_number(row['actual_success_rate'], 3):>10}"
        )
    ece = table.get("expected_calibration_error")
    lines.append(f"expected calibration error: {_number(ece, 3)}")
    return "\n".join(lines)


_MULTISEED_COLUMNS = (
    ("full_success", "full success", 22),
    ("full_controllable", "full controllable", 22),
    ("early_success", "first 500 success", 22),
    ("early_controllable", "first 500 controllable", 24),
)


def _mean_std_cell(pair):
    """Format a (mean, std) ratio pair as percentages, or n/a."""
    if pair is None:
        return "n/a"
    mean_value, std_value = pair
    if mean_value is None:
        return "n/a"
    std_value = 0.0 if std_value is None else std_value
    return f"{mean_value * 100:.2f}% +/- {std_value * 100:.2f}%"


def format_multiseed_table(summary):
    """Return one row per router with seed mean and standard deviation.

    summary maps a router label to metric keys, each holding a
    (mean, std) pair of 0-1 ratios.
    """
    header = f"{'router':<12}" + "".join(
        f"{title:>{width}}" for _, title, width in _MULTISEED_COLUMNS
    )
    lines = [header]
    for label, metrics in summary.items():
        row = f"{label:<12}"
        for key, _, width in _MULTISEED_COLUMNS:
            row += f"{_mean_std_cell(metrics.get(key)):>{width}}"
        lines.append(row)
    return "\n".join(lines)


def format_mean_gateway_share(shares):
    """Return mean gateway shares per router as percentages.

    shares maps a router label to gateway_id -> mean share ratio.
    """
    gateway_ids = sorted(
        {
            gateway_id
            for by_gateway in shares.values()
            for gateway_id in by_gateway
        }
    )
    header = f"{'router':<12}" + "".join(
        f"{gateway_id:>10}" for gateway_id in gateway_ids
    )
    lines = [header]
    for label, by_gateway in shares.items():
        lines.append(
            f"{label:<12}"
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
    """Return paired per-seed mean differences and win counts.

    Each row has label, window, controllable_difference,
    controllable_wins, success_difference, success_wins and seeds.
    """
    header = (
        f"{'comparison':<24}{'window':<12}"
        f"{'controllable diff':>18}{'controllable won':>18}"
        f"{'success diff':>14}{'success won':>14}"
    )
    lines = [header]
    for row in rows:
        seeds = row.get("seeds", 0)
        controllable_won = f"{row.get('controllable_wins', 0)}/{seeds}"
        success_won = f"{row.get('success_wins', 0)}/{seeds}"
        lines.append(
            f"{row.get('label', ''):<24}"
            f"{row.get('window', ''):<12}"
            f"{_signed_percent(row.get('controllable_difference')):>18}"
            f"{controllable_won:>18}"
            f"{_signed_percent(row.get('success_difference')):>14}"
            f"{success_won:>14}"
        )
    return "\n".join(lines)
