"""Tests for the Thompson Sampling configuration constants."""

import unittest

from config.bandit_config import (
    BANDIT_ONLY_PRIOR_MEAN,
    BANDIT_SEED_LABEL,
    DISCOUNT,
    PRIOR_STRENGTH,
    PROB_CEIL,
    PROB_FLOOR,
)


class BanditConfigTests(unittest.TestCase):
    """The bandit settings are present and inside their valid ranges."""

    def test_prior_strength_is_positive(self):
        self.assertEqual(PRIOR_STRENGTH, 20.0)
        self.assertGreater(PRIOR_STRENGTH, 0)

    def test_discount_is_in_valid_range(self):
        self.assertEqual(DISCOUNT, 0.995)
        self.assertGreater(DISCOUNT, 0)
        self.assertLessEqual(DISCOUNT, 1)

    def test_probability_bounds_are_ordered(self):
        self.assertEqual(PROB_FLOOR, 0.01)
        self.assertEqual(PROB_CEIL, 0.99)
        self.assertGreater(PROB_FLOOR, 0)
        self.assertLess(PROB_FLOOR, PROB_CEIL)
        self.assertLess(PROB_CEIL, 1)

    def test_bandit_only_prior_mean_is_in_valid_range(self):
        self.assertEqual(BANDIT_ONLY_PRIOR_MEAN, 0.5)
        self.assertGreater(BANDIT_ONLY_PRIOR_MEAN, 0)
        self.assertLess(BANDIT_ONLY_PRIOR_MEAN, 1)

    def test_seed_label(self):
        self.assertEqual(BANDIT_SEED_LABEL, "thompson")
        self.assertTrue(BANDIT_SEED_LABEL)


if __name__ == "__main__":
    unittest.main()
