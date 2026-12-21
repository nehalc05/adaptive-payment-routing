"""Tests for ML history collection and the dataset split."""

import unittest

from app.gateways.failure_reasons import CUSTOMER
from app.gateways.payment_status import FAILED, SUCCESS
from app.ml.dataset import (
    HISTORY_PAYMENTS_SEED,
    HISTORY_WORLD_SEED,
    TRAINING_SEED,
    build_dataset,
    collect_history,
    split_dataset,
)
from config.context_config import BANKS
from config.gateway_config import GATEWAY_SPECS
from config.simulation_config import SEED


def finished_non_customer(records):
    """Keep the records that are routed, finished and not customer failures."""
    return [
        record
        for record in records
        if record["gateway_id"] is not None
        and record["status"] in (SUCCESS, FAILED)
        and record["failure_category"] != CUSTOMER
    ]


class DatasetTests(unittest.TestCase):
    """History is reproducible and the dataset is clean and well split."""

    @classmethod
    def setUpClass(cls):
        cls.records = collect_history(3000)
        cls.rows = build_dataset(cls.records)

    def test_same_seed_gives_identical_history(self):
        self.assertEqual(self.records, collect_history(3000))

    def test_dataset_excludes_customer_failures_unresolved_and_unroutable(self):
        self.assertEqual(len(self.rows), len(finished_non_customer(self.records)))
        for row in self.rows:
            self.assertIsNotNone(row["gateway_id"])
            self.assertIsNotNone(row["bank"])

    def test_label_is_one_exactly_on_success(self):
        for row, record in zip(self.rows, finished_non_customer(self.records)):
            self.assertEqual(row["label"], 1 if record["status"] == SUCCESS else 0)

    def test_every_gateway_method_and_bank_appears(self):
        self.assertEqual(
            {row["gateway_id"] for row in self.rows},
            {spec["gateway_id"] for spec in GATEWAY_SPECS},
        )
        self.assertEqual(
            {row["payment_method"] for row in self.rows},
            {"UPI", "Cards", "Net Banking"},
        )
        self.assertEqual({row["bank"] for row in self.rows}, set(BANKS))

    def test_split_sizes_and_coverage(self):
        train, validation, test = split_dataset(self.rows, seed=123)
        total = len(self.rows)

        self.assertEqual(len(train), int(total * 0.70))
        self.assertEqual(len(validation), int(total * 0.15))
        self.assertEqual(len(test), total - len(train) - len(validation))

        # Disjoint and complete (compare object identities).
        id_sets = [{id(row) for row in part} for part in (train, validation, test)]
        self.assertEqual(sum(len(ids) for ids in id_sets), total)
        self.assertEqual(
            id_sets[0] | id_sets[1] | id_sets[2], {id(row) for row in self.rows}
        )

    def test_split_is_deterministic(self):
        self.assertEqual(
            split_dataset(self.rows, seed=123), split_dataset(self.rows, seed=123)
        )

    def test_training_seeds_differ_from_base_seed(self):
        self.assertNotEqual(TRAINING_SEED, SEED)
        self.assertNotEqual(HISTORY_WORLD_SEED, SEED)
        self.assertNotEqual(HISTORY_PAYMENTS_SEED, SEED)


if __name__ == "__main__":
    unittest.main()
