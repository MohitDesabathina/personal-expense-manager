from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pem import repo
from pem.db import Database
from pem.service import EntrySplit, LedgerService


class GeneralEntryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.temp.name) / "ledger.db")
        self.db.open()
        self.db.initialise()
        self.service = LedgerService(self.db)
        self.cash = self.service.add_account("Cash", "ASSET")
        self.groceries = self.service.add_account("Groceries", "EXPENSE")
        self.dining = self.service.add_account("Dining", "EXPENSE")

    def tearDown(self) -> None:
        self.db.close()
        self.temp.cleanup()

    def test_statement_cutoff_repeated_splits_and_offsets(self) -> None:
        cash = self.cash.id
        for day in ("02", "01"):
            self.service.save_entry(
                "2026-05-" + day, "Store", "",
                [EntrySplit(cash, -300), EntrySplit(cash, -100), EntrySplit(self.dining.id, 400)],
            )
        writes = self.db.connection().total_changes
        check = self.service.statement_check(cash, "2026-05-01", "0")
        self.assertEqual((check.balance, check.entries, check.difference), (-400, 1, 400))
        self.assertEqual(check.candidates[0][1:], ("2026-05-01", -400))
        match = self.service.statement_check(cash, "2026-05-02", "-8.00")
        self.assertEqual((match.difference, match.candidates), (0, ()))
        self.assertEqual(self.db.connection().total_changes, writes)

    def test_statement_liability_direction_limit_and_validation(self) -> None:
        card = self.service.add_account("Card", "LIABILITY").id
        for _ in range(8):
            self.service.save_entry("2024-02-29", "Shop", "", [EntrySplit(card, -1), EntrySplit(self.dining.id, 1)])
        check = self.service.statement_check(card, "2024-02-29", "-0.07")
        self.assertEqual((check.difference, len(check.candidates)), (1, 5))
        self.assertGreater(check.candidates[0][0], check.candidates[1][0])
        self.assertFalse(self.service.statement_check(card, "2024-02-29", "-0.09").candidates)
        for account, day, value in (
            (card, "2025-02-29", "0"), (card, "2024-02-29", "0.001"), (self.dining.id, "2024-02-29", "1")
        ):
            with self.assertRaises(ValueError):
                self.service.statement_check(account, day, value)

    def test_page_boundary_keeps_all_same_entry_splits_in_the_balance(self) -> None:
        cash = self.cash.id
        self.service.save_entry(
            "2026-05-03", "Later", "", [EntrySplit(cash, -2), EntrySplit(self.dining.id, 2)]
        )
        self.service.save_entry(
            "2026-05-01", "Grouped", "", [EntrySplit(cash, -1)] * 99 + [EntrySplit(self.groceries.id, 99)]
        )
        first = self.service.register_page(cash, page=1, page_size=1)
        self.assertEqual(first.rows[0].running_balance, -99)
        self.assertEqual(first.rows, self.service.list_register(cash)[:1])
        self.assertEqual(self.service.register_page(cash, page=2, page_size=50).rows[-1].running_balance, -101)

    def test_three_split_entry_edit_and_delete_keep_book_balanced(self) -> None:
        receipt = self.service.save_entry(
            "2026-05-03",
            "Market",
            "weekly",
            [
                EntrySplit(self.cash.id, -10_000),
                EntrySplit(self.groceries.id, 6_000, "food"),
                EntrySplit(self.dining.id, 4_000, "lunch"),
            ],
        )
        details = self.service.get_entry(receipt.transaction_id)
        self.assertEqual(len(details.splits), 3)
        self.assertEqual(details.splits[2].memo, "lunch")
        register = self.service.list_register(self.cash.id)
        self.assertEqual(register[0].category, "Split (3)")

        edited = self.service.save_entry(
            "2026-05-04",
            "Market edited",
            "corrected",
            [
                EntrySplit(self.cash.id, -12_000),
                EntrySplit(self.groceries.id, 7_000),
                EntrySplit(self.dining.id, 5_000),
            ],
            transaction_id=receipt.transaction_id,
        )
        self.assertEqual(edited.transaction_id, receipt.transaction_id)
        self.assertIn("Saved #", edited.message)
        self.assertIn("Market edited", edited.message)
        self.assertEqual(self.service.get_entry(receipt.transaction_id).on_date, "2026-05-04")
        self.assertEqual(self.service.list_register(self.cash.id)[0].amount, -12_000)

        deleted = self.service.delete_entry(receipt.transaction_id)
        self.assertIn("Deleted #", deleted.message)
        self.assertIn("Market edited", deleted.message)
        self.assertEqual(self.service.list_register(self.cash.id), [])
        self.assertEqual(self.db.book_check(), [])

    def test_unbalanced_zero_and_excess_split_inputs_are_refused(self) -> None:
        cases = (
            [EntrySplit(self.cash.id, -100), EntrySplit(self.groceries.id, 99)],
            [EntrySplit(self.cash.id, 0), EntrySplit(self.groceries.id, 100)],
            [EntrySplit(self.cash.id, -100)],
        )
        for splits in cases:
            with self.subTest(splits=splits):
                with self.assertRaises(ValueError):
                    self.service.save_entry("2026-05-03", "Bad", "", splits)
        too_many = [EntrySplit(self.cash.id, -1)] + [EntrySplit(self.groceries.id, 1) for _ in range(100)]
        with self.assertRaises(ValueError):
            self.service.save_entry("2026-05-03", "Bad", "", too_many)


class AccountLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.temp.name) / "ledger.db")
        self.db.open()
        self.db.initialise()
        self.service = LedgerService(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self.temp.cleanup()

    def test_rename_archive_restore_and_delete_have_named_feedback(self) -> None:
        account = self.service.add_account("Old name", "ASSET")
        renamed = self.service.rename_account(account.id, "New name")
        self.assertEqual(renamed, "Renamed account Old name to New name")
        with self.assertRaisesRegex(ValueError, "Name in use"):
            self.service.add_account("new NAME", "EXPENSE")
        self.assertEqual(self.service.archive_account(account.id), "Archived account New name")
        self.assertNotIn(account.id, [row.id for row in self.service.list_account_choices()])
        self.assertEqual(self.service.archive_account(account.id, archived=False), "Restored account New name")
        self.assertEqual(self.service.delete_account(account.id), "Deleted account New name")

    def test_used_and_system_accounts_cannot_be_deleted(self) -> None:
        cash = self.service.add_account("Cash", "ASSET")
        category = self.service.add_account("Food", "EXPENSE")
        self.service.add_two_split_entry("2026-05-03", "Shop", "", cash.id, category.id, 100)
        with self.assertRaisesRegex(ValueError, "Cash"):
            self.service.delete_account(cash.id)
        system = next(row for row in self.service.list_accounts() if row.system)
        with self.assertRaisesRegex(ValueError, "system"):
            self.service.delete_account(system.id)


class PagedRegisterTests(unittest.TestCase):
    def test_pages_have_stable_identities_and_exact_running_balances(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            database = Database(Path(temporary) / "ledger.db")
            database.open()
            database.initialise()
            service = LedgerService(database)
            cash = service.add_account("Cash", "ASSET")
            category = service.add_account("Food", "EXPENSE")
            # Populate the disposable fixture in one durable transaction; pagination is the operation under test.
            with database.tx() as connection:
                for index in range(205):
                    repo.add_entry(
                        connection,
                        "2026-05-03",
                        f"Shop {index}",
                        "",
                        [repo.SplitRow(cash.id, -100, ""), repo.SplitRow(category.id, 100, "")],
                    )
            first = service.register_page(cash.id, page=1, page_size=200)
            second = service.register_page(cash.id, page=2, page_size=200)
            self.assertEqual((first.total, first.page_count, len(first.rows)), (205, 2, 200))
            self.assertEqual((second.page, len(second.rows)), (2, 5))
            self.assertEqual(first.rows[0].transaction_id, 1)
            self.assertEqual(second.rows[-1].transaction_id, 205)
            self.assertEqual(second.rows[-1].running_balance, -20_500)
            database.close()


if __name__ == "__main__":
    unittest.main()
