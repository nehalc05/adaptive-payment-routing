"""Metrics, calibration and importance helpers for the ML predictor."""

from sklearn.inspection import permutation_importance
from sklearn.metrics import accuracy_score, brier_score_loss, log_loss, roc_auc_score

from app.ml.features import feature_names
from config.gateway_config import GATEWAYS_BY_ID


def sklearn_seed(seed):
    """Return a seed scikit-learn accepts (it requires a 32-bit integer)."""
    return seed % (2 ** 32)


def score_predictions(probabilities, labels):
    """Return the standard metrics for a set of predicted probabilities."""
    predicted = [1 if probability >= 0.5 else 0 for probability in probabilities]
    return {
        "log_loss": float(log_loss(labels, probabilities)),
        "brier": float(brier_score_loss(labels, probabilities)),
        "accuracy": float(accuracy_score(labels, predicted)),
        "roc_auc": (
            float(roc_auc_score(labels, probabilities))
            if len(set(labels)) > 1
            else None
        ),
    }


def reliability_table(probabilities, labels, buckets=10):
    """Return calibration rows per probability bucket plus the ECE.

    Each row has the bucket range, its count, the mean predicted probability
    and the actual success rate. Empty buckets have None means.
    """
    total = len(probabilities)
    rows = []
    for index in range(buckets):
        low = index / buckets
        high = (index + 1) / buckets
        pairs = [
            (probability, label)
            for probability, label in zip(probabilities, labels)
            if low <= probability < high
            or (index == buckets - 1 and probability == 1.0)
        ]
        count = len(pairs)
        rows.append(
            {
                "bucket": f"{low:.1f}-{high:.1f}",
                "count": count,
                "mean_probability": (
                    sum(probability for probability, _ in pairs) / count
                    if count
                    else None
                ),
                "actual_success_rate": (
                    sum(label for _, label in pairs) / count if count else None
                ),
            }
        )

    calibration_error = None
    if total:
        calibration_error = sum(
            row["count"] / total
            * abs(row["mean_probability"] - row["actual_success_rate"])
            for row in rows
            if row["count"]
        )

    return {
        "buckets": rows,
        "expected_calibration_error": calibration_error,
    }


def global_rate(rows):
    """Return the overall success rate of the rows (a constant predictor)."""
    if not rows:
        return 0.0
    return sum(row["label"] for row in rows) / len(rows)


def config_rate(gateway_id):
    """Return the configured success rate for a gateway."""
    return GATEWAYS_BY_ID[gateway_id].success_rate


def feature_importances(model, features, labels, seed, top=10):
    """Return the most important features for a fitted model.

    Logistic regression uses its coefficients; other models use permutation
    importance on the given data.
    """
    names = feature_names()
    if hasattr(model, "coef_"):
        values = model.coef_[0]
    else:
        result = permutation_importance(
            model, features, labels, n_repeats=5, random_state=sklearn_seed(seed)
        )
        values = result.importances_mean

    # Rank by magnitude: a large negative coefficient matters just as much.
    ranked = sorted(zip(names, values), key=lambda pair: abs(pair[1]), reverse=True)
    return [
        {"feature": name, "importance": float(value)} for name, value in ranked[:top]
    ]
