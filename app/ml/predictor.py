"""A clean interface over the trained success model."""

from app.ml.dataset import TRAINING_SEED
from app.ml.features import build_row_features
from app.ml.train import train_predictor_bundle


class SuccessPredictor:
    """Predicts the success probability of a payment on a gateway.

    Read-only: predicting never changes the object.
    """

    def __init__(self, model, importances):
        self.model = model
        self.importances = importances

    def predict(self, payment, gateway_id):
        """Return P(success | payment context, gateway), between 0 and 1."""
        row = self._row(payment, gateway_id)
        probability = self.model.predict_proba([build_row_features(row)])[0][1]
        return float(probability)

    def rank(self, payment, gateways):
        """Return (gateway_id, probability) pairs, best first.

        Ties keep the order the gateways were given in.
        """
        scored = [
            (gateway.gateway_id, self.predict(payment, gateway.gateway_id))
            for gateway in gateways
        ]
        # sorted() is stable, so equal probabilities keep the gateway order.
        return sorted(scored, key=lambda pair: pair[1], reverse=True)

    @staticmethod
    def _row(payment, gateway_id):
        """Build the dataset-style row the features need."""
        if payment.bank is None:
            raise ValueError("payment.bank is required for prediction.")
        if payment.hour is None:
            raise ValueError("payment.hour is required for prediction.")
        return {
            "payment_method": payment.payment_method,
            "bank": payment.bank,
            "amount": payment.amount,
            "hour": payment.hour,
            "gateway_id": gateway_id,
            "label": 0,  # not used by the features
        }


def build_predictor(seed=TRAINING_SEED, training_count=20000):
    """Train the chosen model and wrap it in a SuccessPredictor."""
    bundle = train_predictor_bundle(seed=seed, training_count=training_count)
    return SuccessPredictor(bundle["model"], bundle["importances"])
