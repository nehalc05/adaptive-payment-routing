"""Train and compare candidate success models."""

from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

from app.ml.dataset import (
    TRAINING_SEED,
    build_dataset,
    collect_history,
    split_dataset,
)
from app.ml.evaluate import (
    config_rate,
    feature_importances,
    global_rate,
    reliability_table,
    score_predictions,
    sklearn_seed,
)
from app.ml.features import build_matrix


def candidate_models(seed):
    """Return the candidate models keyed by name."""
    model_seed = sklearn_seed(seed)
    return {
        "logistic_regression": LogisticRegression(
            C=1.0, max_iter=2000, random_state=model_seed
        ),
        "hist_gradient_boosting": HistGradientBoostingClassifier(
            max_iter=150,
            learning_rate=0.1,
            max_depth=4,
            early_stopping=False,
            random_state=model_seed,
        ),
    }


def train_predictor_bundle(seed=TRAINING_SEED, training_count=20000):
    """Train the candidates, choose one and measure its calibration.

    Returns a dict with the chosen model and name, the comparison results,
    the reliability table, the importances and the test size.
    """
    records = collect_history(training_count, seed=seed)
    rows = build_dataset(records)
    train_rows, validation_rows, test_rows = split_dataset(rows, seed)

    train_features, train_labels = build_matrix(train_rows)
    validation_features, validation_labels = build_matrix(validation_rows)
    test_features, test_labels = build_matrix(test_rows)

    comparison = {}
    fitted = {}
    for name, model in candidate_models(seed).items():
        model.fit(train_features, train_labels)
        validation_probabilities = model.predict_proba(validation_features)[:, 1]
        comparison[name] = {
            "validation": score_predictions(
                validation_probabilities, validation_labels
            )
        }
        fitted[name] = model

    # Pick the model with the lowest validation log-loss.
    chosen_name = min(
        comparison, key=lambda name: comparison[name]["validation"]["log_loss"]
    )
    chosen_model = fitted[chosen_name]

    # Report every candidate on the untouched test split.
    for name, model in fitted.items():
        test_probabilities = model.predict_proba(test_features)[:, 1]
        comparison[name]["test"] = score_predictions(test_probabilities, test_labels)

    # Reference predictors on the same test split.
    constant = global_rate(train_rows)
    comparison["references"] = {
        "global_rate": {
            "test": score_predictions([constant] * len(test_rows), test_labels)
        },
        "config_rate": {
            "test": score_predictions(
                [config_rate(row["gateway_id"]) for row in test_rows], test_labels
            )
        },
    }

    chosen_probabilities = chosen_model.predict_proba(test_features)[:, 1]
    return {
        "model": chosen_model,
        "chosen_model_name": chosen_name,
        "comparison": comparison,
        "reliability": reliability_table(chosen_probabilities, test_labels),
        "importances": feature_importances(
            chosen_model, validation_features, validation_labels, seed
        ),
        "test_size": len(test_rows),
    }
