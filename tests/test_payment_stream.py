"""Tests for the deterministic payment stream."""

import unittest

from app.evaluation.payments import PAYMENT_METHODS, generate_payments


class PaymentStreamTests(unittest.TestCase):
    """The stream is reproducible, valid and has the planned mix."""

    def test_same_seed_gives_identical_stream(self):
        self.assertEqual(generate_payments(200, seed=42), generate_payments(200, seed=42))

    def test_different_seed_gives_different_stream(self):
        self.assertNotEqual(generate_payments(200, seed=42), generate_payments(200, seed=7))

    def test_ids_are_unique_and_ordered(self):
        payments = generate_payments(50, seed=1)
        ids = [payment.payment_id for payment in payments]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids, [f"pay_{index:05d}" for index in range(50)])

    def test_methods_are_valid(self):
        for payment in generate_payments(300, seed=2):
            self.assertIn(payment.payment_method, PAYMENT_METHODS)

    def test_amounts_are_within_range(self):
        for payment in generate_payments(1000, seed=3):
            self.assertGreaterEqual(payment.amount, 1)
            self.assertLessEqual(payment.amount, 250000)

    def test_upi_share_is_close_to_target(self):
        payments = generate_payments(4000, seed=42)
        upi_share = sum(p.payment_method == "UPI" for p in payments) / len(payments)
        self.assertAlmostEqual(upi_share, 0.55, delta=0.05)

    def test_zero_count_gives_empty_list(self):
        self.assertEqual(generate_payments(0, seed=42), [])

    def test_invalid_count_raises(self):
        with self.assertRaises(ValueError):
            generate_payments(-1, seed=42)
        with self.assertRaises(TypeError):
            generate_payments(1.5, seed=42)
        with self.assertRaises(TypeError):
            generate_payments(True, seed=42)


if __name__ == "__main__":
    unittest.main()
