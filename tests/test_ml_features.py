"""Tests for the ML feature builder."""

import math
import unittest

from app.ml.features import build_matrix, build_row_features, feature_names


class FeatureTests(unittest.TestCase):
    """The vector is fixed-size, correctly one-hot encoded and validated."""

    def _row(self, **overrides):
        row = {
            "payment_method": "UPI",
            "bank": "HDFC",
            "amount": 500,
            "hour": 20,
            "gateway_id": "GW_A",
            "label": 1,
        }
        row.update(overrides)
        return row

    def test_length_is_102(self):
        names = feature_names()
        vector = build_row_features(self._row())
        self.assertEqual(len(names), 102)
        self.assertEqual(len(vector), len(names))

    def test_one_hot_groups(self):
        names = feature_names()
        vector = build_row_features(self._row())
        by_name = dict(zip(names, vector))

        self.assertEqual(by_name["gateway=GW_A"], 1.0)
        self.assertEqual(by_name["method=UPI"], 1.0)
        self.assertEqual(by_name["bank=HDFC"], 1.0)
        self.assertEqual(by_name["hour_bucket=evening"], 1.0)
        self.assertEqual(by_name["amount_band=medium"], 1.0)

        # Exactly one 1 per base group.
        for start, end in ((0, 5), (5, 8), (8, 14), (14, 18), (18, 21)):
            self.assertEqual(sum(vector[start:end]), 1.0)

        # Exactly one 1 per crossed group.
        for start, end in ((22, 37), (37, 67), (67, 87), (87, 102)):
            self.assertEqual(sum(vector[start:end]), 1.0)

        self.assertEqual(by_name["gateway_method=GW_A|UPI"], 1.0)
        self.assertEqual(by_name["gateway_bank=GW_A|HDFC"], 1.0)
        self.assertEqual(by_name["gateway_hour_bucket=GW_A|evening"], 1.0)
        self.assertEqual(by_name["gateway_amount_band=GW_A|medium"], 1.0)
        self.assertEqual(by_name["gateway_bank=GW_B|HDFC"], 0.0)

    def test_bucket_and_band_boundaries(self):
        names = feature_names()

        night = build_row_features(self._row(hour=5))
        morning = build_row_features(self._row(hour=6))
        self.assertEqual(night[names.index("hour_bucket=night")], 1.0)
        self.assertEqual(morning[names.index("hour_bucket=morning")], 1.0)

        small = build_row_features(self._row(amount=499))
        medium = build_row_features(self._row(amount=500))
        medium_high = build_row_features(self._row(amount=4999))
        large = build_row_features(self._row(amount=5000))
        self.assertEqual(small[names.index("amount_band=small")], 1.0)
        self.assertEqual(medium[names.index("amount_band=medium")], 1.0)
        self.assertEqual(medium_high[names.index("amount_band=medium")], 1.0)
        self.assertEqual(large[names.index("amount_band=large")], 1.0)

    def test_amount_feature_value(self):
        names = feature_names()
        vector = build_row_features(self._row(amount=1000))
        self.assertAlmostEqual(vector[names.index("log10_amount")], math.log10(1000))

    def test_unknown_values_raise(self):
        for overrides in (
            {"gateway_id": "GW_X"},
            {"payment_method": "wallet"},
            {"bank": "UNKNOWN_BANK"},
        ):
            with self.assertRaises(ValueError):
                build_row_features(self._row(**overrides))

    def test_same_row_gives_same_vector(self):
        row = self._row()
        self.assertEqual(build_row_features(row), build_row_features(dict(row)))

    def test_build_matrix(self):
        rows = [self._row(), self._row(gateway_id="GW_B", label=0)]
        matrix, labels = build_matrix(rows)
        self.assertEqual(len(matrix), 2)
        self.assertEqual(len(matrix[0]), 102)
        self.assertEqual(labels, [1, 0])


if __name__ == "__main__":
    unittest.main()
