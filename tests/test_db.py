from __future__ import annotations

import sqlite3
import stat
import sys
import tempfile
import time
import unittest
from pathlib import Path

from pem.db import DamagedLedgerError, Database, LedgerWriteError
from pem.service import LedgerService


def create_ledger(path: Path) -> Database:
    database = Database(path)
    database.open()
    database.initialise()
    return database


def damage_account_page(path: Path) -> bytes:
    connection = sqlite3.connect(path)
    try:
        page_size = connection.execute("PRAGMA page_size").fetchone()[0]
        root_page = connection.execute("SELECT rootpage FROM sqlite_master WHERE name = 'account'").fetchone()[0]
    finally:
        connection.close()
    damaged = bytearray(path.read_bytes())
    offset = (root_page - 1) * page_size + 16
    for index in range(offset, offset + 64):
        damaged[index] ^= 0xFF
    path.write_bytes(damaged)
    return bytes(damaged)


class DatabaseSettingAndFailureTests(unittest.TestCase):
    def test_required_sqlite_settings_are_read_back(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            database = create_ledger(Path(temporary) / "ledger.db")
            try:
                connection = database.connection()
                self.assertEqual(connection.execute("PRAGMA journal_mode").fetchone()[0], "delete")
                self.assertEqual(connection.execute("PRAGMA synchronous").fetchone()[0], 3)
                self.assertEqual(connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
                self.assertEqual(connection.execute("PRAGMA trusted_schema").fetchone()[0], 0)
                self.assertEqual(connection.execute("PRAGMA busy_timeout").fetchone()[0], 2000)
                if sys.platform == "darwin":
                    self.assertEqual(connection.execute("PRAGMA fullfsync").fetchone()[0], 1)
            finally:
                database.close()

    def test_two_second_busy_wait_rolls_back_and_can_continue(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            database = create_ledger(Path(temporary) / "ledger.db")
            external = sqlite3.connect(database.path, isolation_level=None, timeout=0)
            try:
                external.execute("BEGIN IMMEDIATE")
                started = time.monotonic()
                with self.assertRaisesRegex(LedgerWriteError, "locked"):
                    with database.tx():
                        pass
                elapsed = time.monotonic() - started
                self.assertGreaterEqual(elapsed, 1.5)
                self.assertLess(elapsed, 6.0)
                self.assertFalse(database.connection().in_transaction)
                external.rollback()
                account = LedgerService(database).add_account("After lock", "ASSET")
                self.assertEqual(account.name, "After lock")
            finally:
                external.close()
                database.close()

    def test_max_page_count_failure_is_safe_and_same_connection_recovers(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            database = create_ledger(Path(temporary) / "ledger.db")
            try:
                connection = database.connection()
                page_count = connection.execute("PRAGMA page_count").fetchone()[0]
                connection.execute(f"PRAGMA max_page_count = {page_count}")
                ledger = LedgerService(database)
                with self.assertRaises(LedgerWriteError) as caught:
                    ledger.add_account("Private overflow account" * 200, "ASSET")
                self.assertNotIn("Private overflow account", str(caught.exception))
                self.assertIn("disk space", str(caught.exception))
                self.assertFalse(connection.in_transaction)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM account WHERE NOT system").fetchone()[0], 0)
                connection.execute("PRAGMA max_page_count = 1000000")
                self.assertEqual(ledger.add_account("After capacity recovery", "ASSET").name, "After capacity recovery")
            finally:
                database.close()

    def test_read_only_failure_is_safe_and_ledger_reopens_after_permission_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ledger.db"
            create_ledger(path).close()
            path.chmod(stat.S_IREAD)
            database = Database(path)
            try:
                database.open()
                with self.assertRaises(LedgerWriteError) as caught:
                    LedgerService(database).add_account("Private read only account", "ASSET")
                self.assertNotIn("Private read only account", str(caught.exception))
                self.assertIn("write permission", str(caught.exception))
                self.assertFalse(database.connection().in_transaction)
                self.assertEqual(
                    database.connection().execute("SELECT COUNT(*) FROM account WHERE NOT system").fetchone()[0], 0
                )
            finally:
                database.close()
                path.chmod(stat.S_IREAD | stat.S_IWRITE)
            recovered = Database(path)
            recovered.open()
            try:
                self.assertEqual(LedgerService(recovered).add_account("Writable again", "ASSET").name, "Writable again")
            finally:
                recovered.close()

    def test_damaged_ledger_is_refused_without_changing_its_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ledger.db"
            database = create_ledger(path)
            ledger = LedgerService(database)
            for index in range(20):
                ledger.add_account(f"Cash {index}", "ASSET")
            database.close()
            damaged = damage_account_page(path)
            damaged_database = Database(path)
            try:
                with self.assertRaises(DamagedLedgerError):
                    damaged_database.open()
            finally:
                damaged_database.close()
            self.assertEqual(path.read_bytes(), damaged)

    def test_newer_version_and_foreign_application_files_are_refused_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            newer = root / "newer.db"
            create_ledger(newer).close()
            connection = sqlite3.connect(newer)
            connection.execute("PRAGMA user_version = 2")
            connection.close()
            foreign = root / "foreign.db"
            connection = sqlite3.connect(foreign)
            connection.execute("CREATE TABLE other_application(value TEXT)")
            connection.close()
            for path in (newer, foreign):
                with self.subTest(path=path.name):
                    before = path.read_bytes()
                    with self.assertRaisesRegex(ValueError, "Not a compatible"):
                        Database(path).open()
                    self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
