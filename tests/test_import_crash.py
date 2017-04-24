from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from pem.db import Database
from pem.importing import CsvProfile, ImportService


class ImportCrashTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.database_path = self.root / "ledger.db"
        self.csv_path = self.root / "large-import.csv"
        with self.csv_path.open("w", encoding="utf-8", newline="") as stream:
            stream.write("date,amount,text\n")
            for index in range(100):
                stream.write(f"2026-05-03,-{index + 1}.00,Bank row {index}\n")
        self.profile = CsvProfile(has_header=True)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def child(self, phase: str, journal_mode: str = "DELETE") -> subprocess.Popen[str]:
        environment = os.environ.copy()
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        return subprocess.Popen(
            [
                sys.executable,
                "-m",
                "scripts.import_crash_child",
                str(self.database_path),
                str(self.csv_path),
                phase,
                journal_mode,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=environment,
        )

    @staticmethod
    def stop(process: subprocess.Popen[str]) -> tuple[str, str]:
        if process.poll() is None:
            process.kill()
        return process.communicate(timeout=10)

    @staticmethod
    def evidence(name: str, text: str) -> None:
        path = Path(__file__).resolve().parent.parent / ".runtime" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")

    def reopen_service(self) -> ImportService:
        deadline = time.monotonic() + 10
        while True:
            database = Database(self.database_path)
            try:
                database.open()
                break
            except ValueError:
                database.close()
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.025)
        database.initialise()
        self.database = database
        return ImportService(database)

    def test_k2_hot_journal_recovers_entire_uncommitted_import(self) -> None:
        process = self.child("during")
        journal = Path(str(self.database_path) + "-journal")
        try:
            self.assertEqual(process.stdout.readline().strip(), "IMPORT_BEGIN")  # type: ignore[union-attr]
            deadline = time.monotonic() + 15
            while not journal.exists() and time.monotonic() < deadline:
                time.sleep(0.005)
            self.assertTrue(journal.exists(), "Import never produced a hot rollback journal")
            self.stop(process)
            self.assertTrue(journal.exists(), "Hot journal must remain beside the killed ledger")
            self.reopen_service()
            connection = self.database.connection()
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM import_file").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM import_row").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM import_link").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM txn WHERE source = 'IMPORT'").fetchone()[0], 0)
            self.assertEqual(self.database.book_check(), [])
            self.database.close()
            self.reopen_service()
            self.assertEqual(self.database.book_check(), [])
            self.evidence(
                "k2-evidence.log",
                "K2 PASS hot_journal=1 import_files=0 import_rows=0 import_links=0 imported_txns=0 clean_relaunches=2",
            )
            self.database.close()
        finally:
            self.stop(process)
            if hasattr(self, "database"):
                self.database.close()

    def test_k3_kill_after_commit_before_message_then_reimport_adds_zero(self) -> None:
        process = self.child("after_commit")
        try:
            self.assertEqual(process.stdout.readline().strip(), "IMPORT_BEGIN")  # type: ignore[union-attr]
            external = sqlite3.connect(self.database_path, isolation_level=None, timeout=0)
            committed = False
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and not committed:
                try:
                    committed = external.execute("SELECT COUNT(*) FROM import_file").fetchone()[0] == 1
                except sqlite3.OperationalError:
                    pass
                if not committed:
                    time.sleep(0.005)
            self.assertTrue(committed, "Import did not commit")
            self.assertIsNone(process.poll(), "Child must still be paused before its success message")
            stdout, _stderr = self.stop(process)
            external.close()
            self.assertNotIn("IMPORTED", stdout)
            service = self.reopen_service()
            account_id = (
                self.database.connection().execute("SELECT id FROM account WHERE name_key = 'cash'").fetchone()[0]
            )
            receipt = service.import_file(self.csv_path, account_id, self.profile)
            self.assertEqual((receipt.added, receipt.already_there), (0, 100))
            self.assertEqual(self.database.book_check(), [])
            self.evidence("k3-evidence.log", "K3 PASS committed_before_message=1 reimport_added=0 already_there=100")
            self.database.close()
        finally:
            self.stop(process)
            if hasattr(self, "database"):
                self.database.close()

    def test_k5_journal_off_control_fails_hot_journal_requirement(self) -> None:
        process = self.child("during", "OFF")
        journal = Path(str(self.database_path) + "-journal")
        try:
            self.assertEqual(process.stdout.readline().strip(), "IMPORT_BEGIN")  # type: ignore[union-attr]
            time.sleep(0.5)
            self.assertIsNone(process.poll())
            self.assertFalse(journal.exists(), "Journal-off control cannot satisfy K2's hot-journal precondition")
            self.evidence("k5-evidence.log", "K5 PASS journal_mode=OFF hot_journal=0 k2_precondition_failed=1")
            self.stop(process)
        finally:
            self.stop(process)


if __name__ == "__main__":
    unittest.main()
