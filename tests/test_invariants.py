from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from pem.db import Database


class SplitInvariantTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.temp.name) / "ledger.db")
        self.db.open()
        self.db.initialise()
        with self.db.tx() as connection:
            connection.execute("INSERT INTO account(kind, name, name_key) VALUES ('ASSET', 'Cash', 'cash')")
            connection.execute("INSERT INTO account(kind, name, name_key) VALUES ('EXPENSE', 'Food', 'food')")

    def tearDown(self) -> None:
        self.db.close()
        self.temp.cleanup()

    def _attempt(self, amounts: tuple[int, ...]) -> None:
        with self.db.tx() as connection:
            cursor = connection.execute(
                "INSERT INTO txn(on_date, payee, note, source) VALUES ('2026-05-03', 'Market', '', 'TYPED')"
            )
            txn_id = cursor.lastrowid
            for position, amount in enumerate(amounts):
                connection.execute(
                    "INSERT INTO split(txn_id, account_id, position, memo, amount) VALUES (?, ?, ?, '', ?)",
                    (txn_id, 1 if position == 0 else 2, position + 1, amount),
                )

    def test_balanced_two_split_entry_commits(self) -> None:
        self._attempt((-100, 100))
        with self.db.connection() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM txn").fetchone()[0], 1)

    def test_sqlite_refuses_missing_unbalanced_and_single_split_entries(self) -> None:
        for amounts in ((), (-100,), (-100, 99), (-100, 100, 1)):
            with self.subTest(amounts=amounts):
                with self.assertRaises(sqlite3.IntegrityError):
                    self._attempt(amounts)
        with self.db.connection() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM txn").fetchone()[0], 0)

    def test_update_delete_and_move_cannot_bypass_the_rule(self) -> None:
        self._attempt((-100, 100))
        with self.db.connection() as connection:
            split_id = connection.execute("SELECT id FROM split WHERE amount = 100").fetchone()[0]
        statements = (
            ("UPDATE split SET amount = 99 WHERE id = ?", (split_id,)),
            ("DELETE FROM split WHERE id = ?", (split_id,)),
            ("UPDATE split SET txn_id = txn_id + 1 WHERE id = ?", (split_id,)),
        )
        for sql, parameters in statements:
            with self.subTest(sql=sql):
                with self.assertRaises(sqlite3.IntegrityError):
                    with self.db.tx() as connection:
                        connection.execute(sql, parameters)

    def test_drop_trigger_control_makes_book_check_fail(self) -> None:
        self._attempt((-100, 100))
        with self.db.tx() as connection:
            for trigger in (
                "split_after_insert",
                "split_after_delete",
                "split_after_amount_update",
                "split_move_refused",
            ):
                connection.execute(f"DROP TRIGGER {trigger}")
            connection.execute("UPDATE txn SET imbalance = 999, split_count = 99, defect = 0")
        self.assertTrue(self.db.book_check())


if __name__ == "__main__":
    unittest.main()
