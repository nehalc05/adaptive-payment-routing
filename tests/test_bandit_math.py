"""Tests for the pure Thompson Sampling math helpers."""

import random
import unittest

from app.routing.bandit_math import (
    beta_parameters,
    effective_strength,
    posterior_mean,
    sample_gateway,
)
from config.bandit_config import PROB_CEIL, PROB_FLOOR


class BanditMathTests(unittest.TestCase):
    """Posterior means, Beta parameters and seeded sampling behave as specified."""

    def test_no_evidence_equals_expected_probability(self):
        self.assertAlmostEqual(posterior_mean(0.75, 0, 0, 0, 20), 0.75)
        self.assertAlmostEqual(posterior_mean(0.5, 0.0, 0.0, 10, 20), 0.5)

    def test_live_evidence_moves_mean_in_the_right_direction(self):
        base = posterior_mean(0.5, 0, 0, 0, 20)
        below = posterior_mean(0.5, 0, 1, 0, 20)
        above = posterior_mean(0.5, 1, 0, 0, 20)

        self.assertLess(below, base)
        self.assertGreater(above, base)

    def test_mean_is_clipped_to_configured_bounds(self):
        self.assertEqual(posterior_mean(0.5, 10000, 0, 0, 20), PROB_CEIL)
        self.assertEqual(posterior_mean(0.5, 0, 10000, 0, 20), PROB_FLOOR)
        self.assertEqual(posterior_mean(2.0, 0, 0, 0, 20), PROB_CEIL)
        self.assertEqual(posterior_mean(-1.0, 0, 0, 0, 20), PROB_FLOOR)

    def test_larger_prior_strength_shrinks_live_correction(self):
        expected = 0.5
        small_prior = posterior_mean(expected, 1, 0, 0, 5)
        large_prior = posterior_mean(expected, 1, 0, 0, 20)

        self.assertAlmostEqual(small_prior, 0.7)
        self.assertAlmostEqual(large_prior, 0.55)
        self.assertGreater(abs(small_prior - expected), abs(large_prior - expected))

    def test_effective_strength_adds_prior_and_count(self):
        self.assertEqual(effective_strength(0, 20), 20)
        self.assertEqual(effective_strength(10, 20), 30)
        self.assertEqual(effective_strength(1.5, 0.5), 2.0)

    def test_beta_parameters_are_positive_and_match_mean(self):
        for mean in (0.01, 0.2, 0.5, 0.8, 0.99):
            alpha, beta = beta_parameters(mean, 20)
            self.assertGreater(alpha, 0)
            self.assertGreater(beta, 0)
            self.assertAlmostEqual(alpha / (alpha + beta), mean)

    def test_beta_parameters_reject_invalid_values(self):
        for bad_mean in (0, 1, -0.1, 1.1, 2):
            with self.assertRaises(ValueError):
                beta_parameters(bad_mean, 20)
        for bad_strength in (0, -1, -0.5):
            with self.assertRaises(ValueError):
                beta_parameters(0.5, bad_strength)

    def test_sample_gateway_returns_sample_mean_and_parameters(self):
        rng = random.Random(123)
        sample, mean, alpha, beta = sample_gateway(rng, 0.8, (0, 0, 0), 20)

        self.assertAlmostEqual(mean, 0.8)
        self.assertAlmostEqual(alpha, 16.0)
        self.assertAlmostEqual(beta, 4.0)
        self.assertGreaterEqual(sample, 0.0)
        self.assertLessEqual(sample, 1.0)

        # The returned parameters must reproduce the exact same draw.
        check_rng = random.Random(123)
        self.assertEqual(sample, check_rng.betavariate(alpha, beta))

    def test_same_seed_gives_same_sample_and_different_seeds_differ(self):
        first = sample_gateway(random.Random(77), 0.8, (0, 0, 0), 20)
        second = sample_gateway(random.Random(77), 0.8, (0, 0, 0), 20)
        other = sample_gateway(random.Random(78), 0.8, (0, 0, 0), 20)

        self.assertEqual(first, second)
        self.assertNotEqual(first[0], other[0])

    def test_sample_average_is_within_tolerance_of_mean_over_5000_draws(self):
        rng = random.Random(2025)
        total = 0.0
        count = 5000
        for _ in range(count):
            sample, mean, alpha, beta = sample_gateway(
                rng, 0.8, (0, 0, 0), 20
            )
            total += sample

        self.assertAlmostEqual(total / count, mean, delta=0.02)


if __name__ == "__main__":
    unittest.main()
