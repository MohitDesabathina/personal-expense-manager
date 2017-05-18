from __future__ import annotations

import hashlib
import shutil
import sqlite3
import struct
import tempfile
import time
import unicodedata
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from pem.backup import (
    ABYTES,
    CHUNK_SIZE,
    HEADER_SIZE,
    MAGIC,
    MAX_MEMORY,
    MIN_MEMORY,
    BackupDocument,
    BackupError,
    BackupService,
    BackupSnapshot,
    decrypt_backup,
    encrypt_backup,
    read_backup,
    write_backup,
)
from pem.budgets import BudgetService
from pem.db import APPLICATION_ID, Database
from pem.importing import CsvProfile, ImportService
from pem.recurring import RecurringRuleInput, RecurringService, RuleSplit
from pem.service import LedgerService

PASSWORD = "correct horse battery staple"


def seeded_snapshot(path: Path, entries: int = 3, marker: str = "Original") -> BackupSnapshot:
    database = Database(path)
    database.open()
    try:
        database.initialise()
        # Fixture setup is disposable; every backup/restore operation under test uses EXTRA.
        database.connection().execute("PRAGMA synchronous = OFF")
        ledger = LedgerService(database)
        cash = ledger.add_account("Cash", "ASSET")
        food = ledger.add_account("Food", "EXPENSE")
        for index in range(entries):
            ledger.add_two_split_entry("2026-05-03", f"{marker} {index}", "private-note", cash.id, food.id, 100 + index)
        snapshot = BackupService(database).snapshot()
        database.connection().execute("PRAGMA synchronous = EXTRA")
        self_check = database.book_check()
        if self_check:
            raise AssertionError(self_check)
        return snapshot
    finally:
        database.close()


def open_service(path: Path) -> tuple[Database, BackupService]:
    database = Database(path)
    database.open()
    return database, BackupService(database)


def content_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


shared_fixture: tempfile.TemporaryDirectory | None = None
shared_ledger: Path
shared_snapshot: BackupSnapshot


def setUpModule() -> None:
    global shared_fixture, shared_ledger, shared_snapshot
    shared_fixture = tempfile.TemporaryDirectory()
    shared_ledger = Path(shared_fixture.name) / "fixture.db"
    shared_snapshot = seeded_snapshot(shared_ledger, entries=500)


def tearDownModule() -> None:
    if shared_fixture is not None:
        shared_fixture.cleanup()


def frame_ranges(plain_size: int) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    offset = HEADER_SIZE
    remaining = plain_size
    while remaining > 0:
        size = min(CHUNK_SIZE, remaining) + ABYTES
        ranges.append((offset, offset + size))
        offset += size
        remaining -= min(CHUNK_SIZE, remaining)
    return ranges


class BackupRoundTripTests(unittest.TestCase):
    def test_default_header_checked_write_restore_and_restart(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            live = root / "ledger.db"
            snapshot = seeded_snapshot(live, entries=2)
            backup = root / "may.pemb"
            self.assertEqual(write_backup(backup, snapshot, PASSWORD), 2)
            payload = backup.read_bytes()
            self.assertEqual(payload[:8], MAGIC)
            self.assertEqual(len(payload[:HEADER_SIZE]), 68)
            self.assertEqual(payload[8:12], b"\x01\x00\x00\x00")
            self.assertEqual(struct.unpack(">I", payload[12:16])[0], 3)
            self.assertEqual(struct.unpack(">Q", payload[16:24])[0], 256 * 1024 * 1024)
            self.assertEqual(struct.unpack(">I", payload[64:68])[0], CHUNK_SIZE)
            self.assertNotIn(b"private-note", payload)

            database = Database(live)
            database.open()
            try:
                ledger = LedgerService(database)
                rows = ledger.list_accounts()
                cash = next(row for row in rows if row.name == "Cash")
                food = next(row for row in rows if row.name == "Food")
                ledger.add_two_split_entry("2026-05-04", "After backup", "", cash.id, food.id, 999)
                old_count = database.connection().execute("SELECT COUNT(*) FROM txn").fetchone()[0]
                self.assertEqual(old_count, 3)
                document = read_backup(backup, PASSWORD)
                receipt = BackupService(database).restore(document)
                self.assertEqual(receipt.entries, 2)
                self.assertEqual(receipt.safety_name, "ledger-before-restore.db")
                self.assertEqual(database.book_check(), [])
                self.assertEqual(database.connection().execute("SELECT COUNT(*) FROM txn").fetchone()[0], 2)
            finally:
                database.close()

            database = Database(live)
            database.open()
            try:
                self.assertEqual(database.book_check(), [])
                self.assertEqual(database.connection().execute("SELECT COUNT(*) FROM txn").fetchone()[0], 2)
            finally:
                database.close()
            safety = Database(root / "ledger-before-restore.db")
            safety.open()
            try:
                self.assertEqual(safety.book_check(), [])
                self.assertEqual(safety.connection().execute("SELECT COUNT(*) FROM txn").fetchone()[0], 3)
            finally:
                safety.close()
            self.assertFalse(Path(str(backup) + ".part").exists())

    def test_every_persistent_table_and_kwd_survive_restore_and_restart(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            live = root / "ledger.db"
            database = Database(live)
            database.open()
            try:
                database.initialise("KWD")
                ledger = LedgerService(database)
                cash = ledger.add_account("Cash", "ASSET")
                food = ledger.add_account("Food", "EXPENSE")
                statement = root / "statement.csv"
                statement.write_text("2026-05-02,-1.234,Bank row\n", encoding="utf-8")
                ImportService(database).import_file(statement, cash.id, CsvProfile())
                BudgetService(database).set_budget(food.id, "2026-05", 5000, "ALL", "FROM_NOW")
                recurring = RecurringService(database)
                rule = recurring.add_rule(
                    RecurringRuleInput(
                        "Rent",
                        "MONTH",
                        1,
                        "2026-05-03",
                        False,
                        None,
                        "Landlord",
                        "",
                        (RuleSplit(cash.id, -2000), RuleSplit(food.id, 2000)),
                    )
                )
                recurring.post_due([(rule.rule_id, 0)], today=date(2026, 5, 3))
                tables = (
                    "book",
                    "account",
                    "txn",
                    "split",
                    "budget",
                    "recurring",
                    "recurring_split",
                    "recurring_done",
                    "import_profile",
                    "import_file",
                    "import_row",
                    "import_link",
                )
                expected = {
                    table: database.connection().execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
                    for table in tables
                }
                self.assertTrue(all(expected.values()))
                snapshot = BackupService(database).snapshot()
                backup = root / "all.pemb"
                write_backup(backup, snapshot, PASSWORD, passes=1, memory=MIN_MEMORY)
                ledger.add_two_split_entry("2026-05-04", "After backup", "", cash.id, food.id, 999)
                receipt = BackupService(database).restore(read_backup(backup, PASSWORD))
                self.assertEqual((receipt.currency, receipt.decimals), ("KWD", 3))
                actual = {
                    table: database.connection().execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
                    for table in tables
                }
                self.assertEqual(actual, expected)
            finally:
                database.close()
            database = Database(live)
            database.open()
            try:
                self.assertEqual(database.book_check(), [])
                restarted = {
                    table: database.connection().execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
                    for table in tables
                }
                self.assertEqual(restarted, expected)
            finally:
                database.close()

    def test_unicode_password_nfc_and_minimum_length(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot = seeded_snapshot(root / "ledger.db", entries=1)
            composed = "pässword-長い-123"
            decomposed = unicodedata.normalize("NFD", composed)
            payload = encrypt_backup(snapshot, composed, passes=1, memory=MIN_MEMORY)
            self.assertEqual(decrypt_backup(payload, decomposed).data, snapshot.data)
            with self.assertRaisesRegex(ValueError, "at least 12"):
                encrypt_backup(snapshot, "short", passes=1, memory=MIN_MEMORY)
            with self.assertRaisesRegex(ValueError, "Wrong password, or the file is damaged"):
                decrypt_backup(payload, "incorrect password")


class BackupCorruptionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fixture_encoded = encrypt_backup(shared_snapshot, PASSWORD, passes=1, memory=MIN_MEMORY)

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        shutil.copyfile(shared_ledger, self.root / "ledger.db")
        self.snapshot = shared_snapshot
        self.encoded = self.fixture_encoded

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def assert_damaged(self, payload: bytes, label: str) -> None:
        with self.subTest(label=label):
            before = content_hash(self.root / "ledger.db")
            with self.assertRaises(BackupError) as caught:
                decrypt_backup(payload, PASSWORD)
            self.assertNotIn(PASSWORD, str(caught.exception))
            self.assertNotIn(str(self.root), str(caught.exception))
            self.assertEqual(content_hash(self.root / "ledger.db"), before)

    def test_every_header_byte_is_authenticated_or_validated(self) -> None:
        for offset in range(HEADER_SIZE):
            changed = bytearray(self.encoded)
            changed[offset] ^= 1
            self.assert_damaged(bytes(changed), f"header byte {offset}")

    def test_changed_dropped_swapped_repeated_appended_and_truncated_frames(self) -> None:
        ranges = frame_ranges(len(self.snapshot.data))
        self.assertGreaterEqual(len(ranges), 3)
        for index, (start, end) in enumerate(ranges):
            changed = bytearray(self.encoded)
            changed[start + 3] ^= 1
            self.assert_damaged(bytes(changed), f"changed frame {index}")
            self.assert_damaged(self.encoded[:start] + self.encoded[end:], f"dropped frame {index}")
        first, second = ranges[:2]
        first_frame = self.encoded[slice(*first)]
        second_frame = self.encoded[slice(*second)]
        self.assert_damaged(
            self.encoded[: first[0]] + second_frame + first_frame + self.encoded[second[1] :], "swapped frames"
        )
        self.assert_damaged(
            self.encoded[: second[0]] + first_frame + self.encoded[second[0] :], "repeated frame"
        )
        self.assert_damaged(self.encoded + second_frame, "frame after FINAL")
        self.assert_damaged(self.encoded + b"trailing", "bytes after FINAL")
        self.assert_damaged(self.encoded[:-1], "truncated FINAL frame")
        self.assert_damaged(self.encoded[: ranges[-1][0]], "missing FINAL")
        self.assert_damaged(self.encoded[:HEADER_SIZE], "header only")

    def test_hostile_parameters_are_rejected_before_key_allocation(self) -> None:
        replacements = {
            "magic": (0, b"NOTPEMB!"),
            "kdf": (8, b"\x02\x00\x00\x00"),
            "passes low": (12, struct.pack(">I", 0)),
            "passes high": (12, struct.pack(">I", 11)),
            "memory low": (16, struct.pack(">Q", MIN_MEMORY - 1)),
            "memory high": (16, struct.pack(">Q", MAX_MEMORY + 1)),
            "chunk": (64, struct.pack(">I", CHUNK_SIZE + 1)),
        }
        for label, (offset, replacement) in replacements.items():
            with self.subTest(label=label), patch(
                "pem.backup.pwhash.argon2id.kdf", side_effect=AssertionError("KDF must not run")
            ):
                changed = bytearray(self.encoded[:HEADER_SIZE])
                changed[offset : offset + len(replacement)] = replacement
                with self.assertRaises(BackupError):
                    decrypt_backup(bytes(changed), PASSWORD)


class BackupValidationAndFailureTests(unittest.TestCase):
    def changed_snapshot(self, change: str) -> BackupSnapshot:
        with tempfile.TemporaryDirectory() as temporary:
            original = seeded_snapshot(Path(temporary) / "ledger.db", entries=1)
            connection = sqlite3.connect(":memory:")
            try:
                connection.deserialize(original.data)
                if change == "application":
                    connection.execute(f"PRAGMA application_id = {APPLICATION_ID + 1}")
                elif change == "version":
                    connection.execute("PRAGMA user_version = 2")
                elif change == "schema":
                    connection.execute("CREATE TABLE unexpected(value INTEGER) STRICT")
                elif change == "book":
                    connection.execute("UPDATE txn SET imbalance = 1 WHERE id = 1")
                else:
                    raise AssertionError(change)
                connection.commit()
                return BackupSnapshot(connection.serialize(), original.entries)
            finally:
                connection.close()

    def test_application_version_schema_and_book_are_validated_in_memory(self) -> None:
        for change in ("application", "version", "schema", "book"):
            with self.subTest(change=change):
                changed = self.changed_snapshot(change)
                payload = encrypt_backup(changed, PASSWORD, passes=1, memory=MIN_MEMORY)
                with self.assertRaisesRegex(BackupError, "compatible|schema|book check"):
                    decrypt_backup(payload, PASSWORD)

    def test_failed_replacement_preserves_previous_backup_and_removes_part(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            destination = root / "private-backup-path.pemb"
            destination.write_bytes(b"previous backup")
            snapshot = seeded_snapshot(root / "ledger.db", entries=1)
            with (
                patch("pem.backup.os.replace", side_effect=OSError("private operating system detail")),
                patch("pem.backup.time.sleep", return_value=None),
                self.assertRaises(BackupError) as caught,
            ):
                write_backup(destination, snapshot, PASSWORD, passes=1, memory=MIN_MEMORY)
            self.assertEqual(destination.read_bytes(), b"previous backup")
            self.assertFalse(Path(str(destination) + ".part").exists())
            self.assertNotIn("private operating system detail", str(caught.exception))
            self.assertNotIn(str(root), str(caught.exception))

    def test_injected_mid_restore_failure_rolls_back_live_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            live = root / "ledger.db"
            seeded_snapshot(live, entries=2, marker="Old")
            replacement = shared_snapshot
            document = BackupDocument(replacement.data, replacement.entries)
            database = Database(live)
            database.open()
            before = content_hash(live)

            def fail(remaining: int, total: int) -> None:
                if 0 < remaining < total:
                    raise RuntimeError("injected private restore failure")

            try:
                service = BackupService(database, restore_pages=1, restore_progress=fail)
                with self.assertRaisesRegex(BackupError, "did not finish"):
                    service.restore(document)
                self.assertFalse(database.connection().in_transaction)
                self.assertEqual(database.book_check(), [])
                self.assertEqual(content_hash(live), before)
                self.assertEqual(database.connection().execute("SELECT COUNT(*) FROM txn").fetchone()[0], 2)
            finally:
                database.close()

    def test_external_write_lock_times_out_without_changing_ledger_then_retry_works(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            live = root / "ledger.db"
            seeded_snapshot(live, entries=1, marker="Old")
            replacement = seeded_snapshot(root / "replacement.db", entries=2, marker="New")
            database = Database(live)
            database.open()
            external = sqlite3.connect(live, isolation_level=None, timeout=0)
            try:
                external.execute("BEGIN IMMEDIATE")
                started = time.monotonic()
                with self.assertRaisesRegex(BackupError, "Another program is using the ledger"):
                    BackupService(database).restore(BackupDocument(replacement.data, replacement.entries))
                self.assertLess(time.monotonic() - started, 5)
                self.assertEqual(database.connection().execute("SELECT COUNT(*) FROM txn").fetchone()[0], 1)
                self.assertEqual(database.book_check(), [])
                external.rollback()
                receipt = BackupService(database).restore(BackupDocument(replacement.data, replacement.entries))
                self.assertEqual(receipt.entries, 2)
            finally:
                external.close()
                database.close()

    def test_memory_allocation_failure_is_safe_and_leaves_old_backup(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            destination = root / "backup.pemb"
            destination.write_bytes(b"old")
            snapshot = seeded_snapshot(root / "ledger.db", entries=1)
            with (
                patch("pem.backup.pwhash.argon2id.kdf", side_effect=MemoryError),
                self.assertRaisesRegex(BackupError, "Not enough memory"),
            ):
                write_backup(destination, snapshot, PASSWORD, passes=1, memory=MIN_MEMORY)
            self.assertEqual(destination.read_bytes(), b"old")
            self.assertFalse(Path(str(destination) + ".part").exists())


if __name__ == "__main__":
    unittest.main()
