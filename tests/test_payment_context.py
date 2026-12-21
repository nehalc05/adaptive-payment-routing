"""Tests for payment context fields and the bank-aware generator."""

import unittest
from dataclasses import FrozenInstanceError

from app.evaluation.payments import generate_payments
from app.routing.payment import Payment
from config.context_config import BANK_WEIGHTS, BANKS


# Golden values captured from the generator BEFORE bank support was added.
GOLDEN_FIRST_50 = [
    ("pay_00000", "UPI", 339),
    ("pay_00001", "UPI", 223),
    ("pay_00002", "UPI", 33291),
    ("pay_00003", "UPI", 1440),
    ("pay_00004", "UPI", 309),
    ("pay_00005", "Cards", 23195),
    ("pay_00006", "Cards", 1469),
    ("pay_00007", "UPI", 364),
    ("pay_00008", "UPI", 4289),
    ("pay_00009", "Net Banking", 371),
    ("pay_00010", "Cards", 365),
    ("pay_00011", "Cards", 480),
    ("pay_00012", "UPI", 886),
    ("pay_00013", "UPI", 3165),
    ("pay_00014", "UPI", 2006),
    ("pay_00015", "Cards", 129),
    ("pay_00016", "UPI", 421),
    ("pay_00017", "Net Banking", 42),
    ("pay_00018", "Cards", 3913),
    ("pay_00019", "UPI", 345),
    ("pay_00020", "UPI", 319),
    ("pay_00021", "Cards", 134),
    ("pay_00022", "Cards", 42),
    ("pay_00023", "Cards", 3973),
    ("pay_00024", "UPI", 4484),
    ("pay_00025", "Cards", 4),
    ("pay_00026", "UPI", 240),
    ("pay_00027", "Cards", 425),
    ("pay_00028", "Cards", 3793),
    ("pay_00029", "UPI", 1268),
    ("pay_00030", "UPI", 8932),
    ("pay_00031", "Cards", 191),
    ("pay_00032", "UPI", 442),
    ("pay_00033", "Cards", 1151),
    ("pay_00034", "UPI", 45114),
    ("pay_00035", "UPI", 360),
    ("pay_00036", "Net Banking", 4807),
    ("pay_00037", "UPI", 499),
    ("pay_00038", "Cards", 10),
    ("pay_00039", "Cards", 153),
    ("pay_00040", "Net Banking", 471),
    ("pay_00041", "UPI", 97),
    ("pay_00042", "UPI", 279),
    ("pay_00043", "Net Banking", 207),
    ("pay_00044", "Cards", 394),
    ("pay_00045", "Net Banking", 349),
    ("pay_00046", "UPI", 82),
    ("pay_00047", "Net Banking", 17986),
    ("pay_00048", "Cards", 3774),
    ("pay_00049", "Cards", 29398),
]


class PaymentContextTests(unittest.TestCase):
    """Banks are added without changing the existing payment stream."""

    def test_old_stream_is_unchanged(self):
        payments = generate_payments(50, seed=42)
        self.assertEqual(
            [(p.payment_id, p.payment_method, p.amount) for p in payments],
            GOLDEN_FIRST_50,
        )

    def test_banks_only_add_banks(self):
        without_banks = generate_payments(200, seed=42)
        with_banks = generate_payments(200, seed=42, with_banks=True)

        self.assertEqual(
            [(p.payment_id, p.payment_method, p.amount) for p in without_banks],
            [(p.payment_id, p.payment_method, p.amount) for p in with_banks],
        )
        self.assertTrue(all(p.bank in BANKS for p in with_banks))
        self.assertTrue(all(p.bank is None for p in without_banks))

    def test_bank_mix_matches_weights(self):
        payments = generate_payments(4000, seed=42, with_banks=True)
        for bank, weight in BANK_WEIGHTS.items():
            share = sum(p.bank == bank for p in payments) / len(payments)
            self.assertAlmostEqual(share, weight, delta=0.05)

    def test_same_seed_gives_identical_banks(self):
        self.assertEqual(
            [p.bank for p in generate_payments(200, seed=42, with_banks=True)],
            [p.bank for p in generate_payments(200, seed=42, with_banks=True)],
        )

    def test_bank_and_hour_validation(self):
        with self.assertRaises(ValueError):
            Payment("p", "UPI", 100, bank="UNKNOWN")
        with self.assertRaises(TypeError):
            Payment("p", "UPI", 100, hour=1.5)
        with self.assertRaises(TypeError):
            Payment("p", "UPI", 100, hour=True)
        with self.assertRaises(ValueError):
            Payment("p", "UPI", 100, hour=24)
        with self.assertRaises(ValueError):
            Payment("p", "UPI", 100, hour=-1)

    def test_payment_stays_frozen(self):
        payment = Payment("p", "UPI", 100, bank="HDFC", hour=9)
        with self.assertRaises(FrozenInstanceError):
            payment.bank = "SBI"
        with self.assertRaises(FrozenInstanceError):
            payment.hour = 10


if __name__ == "__main__":
    unittest.main()
