from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pem.db import Database
from pem.service import LedgerService


class LedgerSliceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "ledger.db"
        self.db = Database(self.path)
        self.db.open()
        self.db.initialise(currency="USD")
        self.service = LedgerService(self.db)

    def tearDown(self) -> None:
        self.db.close()
        self.temp.cleanup()

    def test_account_and_entry_survive_reopen_with_visible_identity(self) -> None:
        account = self.service.add_account("Everyday Card", "ASSET")
        category = self.service.add_account("Groceries", "EXPENSE")
        first = self.service.add_two_split_entry("2026-05-03", "Corner Market", "weekly", account.id, category.id, 4520)
        second = self.service.add_two_split_entry(
            "2026-05-03", "Corner Market", "weekly", account.id, category.id, 4520
        )
        self.assertNotEqual(first.transaction_id, second.transaction_id)
        self.assertIn("#1", first.message)
        self.assertIn("Corner Market", first.message)
        self.assertIn("45.20", first.message)

        self.db.close()
        self.db = Database(self.path)
        self.db.open()
        self.db.initialise()
        self.service = LedgerService(self.db)
        rows = self.service.list_register(account.id)
        self.assertEqual(len(rows), 2)
        self.assertEqual({row.transaction_id for row in rows}, {first.transaction_id, second.transaction_id})
        self.assertEqual([row.amount for row in rows], [-4520, -4520])
        self.assertEqual([row.category for row in rows], ["Groceries", "Groceries"])
        self.assertEqual(rows[-1].running_balance, -9040)

    def test_duplicate_normalised_account_name_is_refused(self) -> None:
        self.service.add_account("Everyday Card", "ASSET")
        with self.assertRaisesRegex(ValueError, "Name in use"):
            self.service.add_account("  everyday\u00a0card ", "EXPENSE")


if __name__ == "__main__":
    unittest.main()
