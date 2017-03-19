from __future__ import annotations

import random
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pem.budgets import BudgetService, rollover
from pem.db import Database
from pem.service import EntrySplit, LedgerService


class RolloverFormulaTests(unittest.TestCase):
    def test_worked_example_for_all_three_modes(self) -> None:
        spends = {"2026-05": 8000, "2026-06": 15000, "2026-07": 6000}
        expected = {
            "NONE": [2000, -5000, 4000],
            "SURPLUS": [2000, -3000, 4000],
            "ALL": [2000, -3000, 1000],
        }
        for mode, available in expected.items():
            with self.subTest(mode=mode):
                schedule = {month: (10000, mode) for month in spends}
                actual = [rollover(schedule, spends, month).available for month in spends]
                self.assertEqual(actual, available)

    def test_one_thousand_seeded_series_match_closed_forms(self) -> None:
        rng = random.Random(20170102)
        for seed in range(1000):
            budget = rng.randrange(0, 20000)
            months = [f"2026-{month:02d}" for month in range(1, 13)]
            spends = {month: rng.randrange(0, 30000) for month in months}
            for mode in ("NONE", "SURPLUS", "ALL"):
                schedule = {month: (budget, mode) for month in months}
                running = 0
                minimum = 0
                for month in months:
                    result = rollover(schedule, spends, month)
                    running += budget - spends[month]
                    minimum = min(minimum, running)
                    if mode == "ALL":
                        self.assertEqual(result.available, running, (seed, month, mode))
                        self.assertEqual(result.next_carry, running, (seed, month, mode))
                    elif mode == "SURPLUS":
                        self.assertEqual(result.next_carry, running - minimum, (seed, month, mode))
                    else:
                        self.assertEqual(result.next_carry, 0, (seed, month, mode))


class BudgetServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.db = Database(self.root / "ledger.db")
        self.db.open()
        connection = self.db.connection()
        connection.execute("PRAGMA synchronous = OFF")
        try:
            self.db.initialise()
            self.ledger = LedgerService(self.db)
            self.cash = self.ledger.add_account("Cash", "ASSET")
            self.food = self.ledger.add_account("Groceries", "EXPENSE")
        finally:
            # Only disposable fixture creation skips fsync; budget operations under test use EXTRA.
            connection.execute("PRAGMA synchronous = EXTRA")
        self.service = BudgetService(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self.temporary.cleanup()

    def test_first_ever_temporary_budget_writes_tombstone_and_zero_is_not_null(self) -> None:
        feedback = self.service.set_budget(self.food.id, "2026-05", 40000, "SURPLUS", "THIS_MONTH")
        self.assertIn("Groceries: 400.00 for May 2026 only", feedback)
        rows = (
            self.db.connection()
            .execute(
                "SELECT from_month, amount, rollover FROM budget WHERE category_id = ? ORDER BY from_month",
                (self.food.id,),
            )
            .fetchall()
        )
        self.assertEqual(rows, [("2026-05", 40000, "SURPLUS"), ("2026-06", None, None)])
        self.assertFalse(self.service.budget_for(self.food.id, "2026-06").budgeted)
        self.service.set_budget(self.food.id, "2026-07", 0, "NONE", "FROM_NOW")
        zero = self.service.budget_for(self.food.id, "2026-07")
        self.assertTrue(zero.budgeted)
        self.assertEqual((zero.amount, zero.available, zero.carry), (0, 0, 0))

    def test_temporary_override_restores_prior_amount_and_mode(self) -> None:
        self.service.set_budget(self.food.id, "2026-01", 25000, "ALL", "FROM_NOW")
        self.service.set_budget(self.food.id, "2026-05", 40000, "NONE", "THIS_MONTH")
        restored = self.service.budget_for(self.food.id, "2026-06")
        self.assertEqual((restored.amount, restored.rollover), (25000, "ALL"))

    def test_unbudgeted_gap_resets_every_mode_and_restart_recomputes_old_edits(self) -> None:
        for mode in ("NONE", "SURPLUS", "ALL"):
            with self.subTest(mode=mode):
                category = self.ledger.add_account(f"Category {mode}", "EXPENSE")
                self.service.set_budget(category.id, "2026-01", 10000, mode, "FROM_NOW")
                self.service.set_budget(category.id, "2026-02", None, None, "FROM_NOW")
                self.service.set_budget(category.id, "2026-03", 10000, mode, "FROM_NOW")
                receipt = self.ledger.add_two_split_entry("2026-01-15", "Shop", "", self.cash.id, category.id, 8000)
                self.assertFalse(self.service.budget_for(category.id, "2026-02").budgeted)
                march = self.service.budget_for(category.id, "2026-03")
                self.assertEqual((march.carry, march.available), (0, 10000))
                details = self.ledger.get_entry(receipt.transaction_id)
                splits = list(details.splits)
                splits[0] = EntrySplit(self.cash.id, -6000)
                splits[1] = EntrySplit(category.id, 6000)
                self.ledger.save_entry(details.on_date, details.payee, details.note, splits, receipt.transaction_id)
        self.db.close()
        self.db = Database(self.root / "ledger.db")
        self.db.open()
        self.db.initialise()
        self.service = BudgetService(self.db)
        self.ledger = LedgerService(self.db)
        for mode in ("NONE", "SURPLUS", "ALL"):
            category = next(row for row in self.ledger.list_accounts() if row.name == f"Category {mode}")
            self.assertEqual(self.service.budget_for(category.id, "2026-03").carry, 0)
        self.assertEqual(self.db.book_check(), [])

    def test_old_spending_correction_recomputes_later_carry(self) -> None:
        self.service.set_budget(self.food.id, "2026-01", 10000, "ALL", "FROM_NOW")
        receipt = self.ledger.add_two_split_entry("2026-01-15", "Shop", "", self.cash.id, self.food.id, 8000)
        self.assertEqual(self.service.budget_for(self.food.id, "2026-02").carry, 2000)
        details = self.ledger.get_entry(receipt.transaction_id)
        splits = [EntrySplit(self.cash.id, -6000), EntrySplit(self.food.id, 6000)]
        self.ledger.save_entry(details.on_date, details.payee, details.note, splits, receipt.transaction_id)
        self.assertEqual(self.service.budget_for(self.food.id, "2026-02").carry, 4000)

    def test_invalid_negative_and_unpaired_budgets_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            self.service.set_budget(self.food.id, "2026-05", -1, "NONE", "FROM_NOW")
        with self.assertRaises(ValueError):
            self.service.set_budget(self.food.id, "2026-05", None, "NONE", "FROM_NOW")
        with self.assertRaises(ValueError):
            self.service.set_budget(self.food.id, "2026-05", 100, "SURPLUS", "THIS_MONTH_ONLY")

    def test_external_lock_and_injected_tombstone_failure_roll_back(self) -> None:
        external = sqlite3.connect(self.db.path, isolation_level=None, timeout=0)
        external.execute("BEGIN IMMEDIATE")
        try:
            with self.assertRaises(sqlite3.OperationalError):
                self.service.set_budget(self.food.id, "2026-05", 100, "NONE", "FROM_NOW")
        finally:
            external.rollback()
            external.close()
        with patch("pem.budgets.repo.upsert_budget", side_effect=OSError("injected")):
            with self.assertRaises(OSError):
                self.service.set_budget(self.food.id, "2026-05", 100, "NONE", "THIS_MONTH")
        self.assertEqual(self.db.connection().execute("SELECT COUNT(*) FROM budget").fetchone()[0], 0)
        self.assertEqual(
            self.service.set_budget(self.food.id, "2026-05", 100, "NONE", "THIS_MONTH").startswith("Groceries:"), True
        )
        self.assertEqual(self.db.book_check(), [])


if __name__ == "__main__":
    unittest.main()
