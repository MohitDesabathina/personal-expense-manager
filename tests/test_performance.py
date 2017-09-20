from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pem import repo
from pem.budgets import BudgetService
from pem.db import Database
from pem.service import EntrySplit, LedgerService


class PopulatedReadPerformanceTests(unittest.TestCase):
    def test_first_register_page_uses_bounded_sqlite_work_and_preserves_balances(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            database = Database(Path(temporary) / "ledger.db")
            database.open()
            database.initialise()
            service = LedgerService(database)
            cash = service.add_account("Cash", "ASSET")
            food = service.add_account("Food", "EXPENSE")
            with database.tx() as connection:
                for index in range(205):
                    repo.add_entry(
                        connection,
                        "2026-05-03",
                        f"Shop {index}",
                        "",
                        [repo.SplitRow(cash.id, -100, ""), repo.SplitRow(food.id, 100, "")],
                    )
            operations = 0

            def progress() -> int:
                nonlocal operations
                operations += 1
                return int(operations > 10_000)

            connection = database.connection()
            connection.set_progress_handler(progress, 100)
            try:
                first = service.register_page(cash.id, page=1, page_size=200)
                second = service.register_page(cash.id, page=2, page_size=200)
            finally:
                connection.set_progress_handler(None, 100)
                database.close()
            self.assertLessEqual(operations, 10_000)
            self.assertEqual(len(first.rows), 200)
            self.assertEqual(first.rows[-1].running_balance, -20_000)
            self.assertEqual(second.rows[-1].running_balance, -20_500)

    def test_register_balance_keeps_all_same_transaction_splits_as_peers(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            database = Database(Path(temporary) / "ledger.db")
            database.open()
            database.initialise()
            service = LedgerService(database)
            cash = service.add_account("Cash", "ASSET")
            food = service.add_account("Food", "EXPENSE")
            savings = service.add_account("Savings", "ASSET")
            service.save_entry(
                "2026-05-03",
                "Two cash splits",
                "",
                [
                    EntrySplit(cash.id, -100),
                    EntrySplit(cash.id, -200),
                    EntrySplit(food.id, 250),
                    EntrySplit(savings.id, 50),
                ],
            )
            rows = service.list_register(cash.id)
            database.close()
            self.assertEqual([row.running_balance for row in rows], [-300, -300])

    def test_budget_screen_uses_bulk_spending_and_preserves_rollover(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            database = Database(Path(temporary) / "ledger.db")
            database.open()
            database.initialise()
            service = LedgerService(database)
            budgets = BudgetService(database)
            cash = service.add_account("Cash", "ASSET")
            categories = [service.add_account(f"Category {index}", "EXPENSE") for index in range(3)]
            for category in categories:
                budgets.set_budget(category.id, "2025-01", 10_000, "ALL", "FROM_NOW")
                service.add_two_split_entry("2025-01-15", "Shop", "", cash.id, category.id, 2_500)
            with patch("pem.budgets.repo.category_spending", wraps=repo.category_spending) as spending:
                rows = budgets.month_rows("2026-01")
            database.close()
            selected = [row for row in rows if row.category_id in {category.id for category in categories}]
            self.assertLessEqual(spending.call_count, 3)
            self.assertTrue(all(row.budgeted for row in selected))
            self.assertTrue(all(row.spent == 0 for row in selected))
            self.assertTrue(all(row.carry == 117_500 for row in selected))
            self.assertTrue(all(row.available == 127_500 for row in selected))
    def test_budget_screen_keeps_current_spending_for_unbudgeted_categories(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            database = Database(Path(temporary) / "ledger.db")
            database.open()
            database.initialise()
            service = LedgerService(database)
            budgets = BudgetService(database)
            cash = service.add_account("Cash", "ASSET")
            food = service.add_account("Food", "EXPENSE")
            service.add_two_split_entry("2026-01-15", "Shop", "", cash.id, food.id, 2_500)
            rows = budgets.month_rows("2026-01")
            database.close()
            selected = next(row for row in rows if row.category_id == food.id)
            self.assertFalse(selected.budgeted)
            self.assertEqual(selected.spent, 2_500)
            self.assertIsNone(selected.available)


class ExistingLedgerStartupTests(unittest.TestCase):
    def test_reopening_existing_ledger_uses_quick_check_not_full_per_entry_check(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ledger.db"
            database = Database(path)
            database.open()
            database.initialise()
            database.close()
            database = Database(path)
            database.open()
            try:
                with patch("pem.db.book_check", side_effect=AssertionError("full book check used")):
                    database.initialise()
            finally:
                database.close()


if __name__ == "__main__":
    unittest.main()
