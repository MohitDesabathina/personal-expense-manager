from __future__ import annotations

import hashlib
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pem.backup import BackupService, write_backup
from pem.db import Database
from pem.service import LedgerService

PASSWORD = "K4 synthetic backup password"


def digest(path: Path) -> str:
    connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        content = (
            connection.execute("PRAGMA application_id").fetchone()[0],
            connection.execute("PRAGMA user_version").fetchone()[0],
            tuple(connection.iterdump()),
        )
        return hashlib.sha256(repr(content).encode("utf-8")).hexdigest()
    finally:
        connection.close()


def create_ledger(path: Path, entries: int, marker: str) -> bytes:
    database = Database(path)
    database.open()
    try:
        database.initialise()
        ledger = LedgerService(database)
        cash = ledger.add_account("Cash", "ASSET")
        food = ledger.add_account("Food", "EXPENSE")
        for index in range(entries):
            ledger.add_two_split_entry("2026-05-03", f"{marker} {index}", "", cash.id, food.id, 100 + index)
        return BackupService(database).snapshot().data
    finally:
        database.close()


class RestoreCrashTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.live = self.root / "ledger.db"
        create_ledger(self.live, 2, "Old")
        self.old_hash = digest(self.live)
        replacement_path = self.root / "new.db"
        create_ledger(replacement_path, 500, "New")
        self.new_hash = digest(replacement_path)
        database = Database(replacement_path)
        database.open()
        try:
            replacement = BackupService(database).snapshot().data
        finally:
            database.close()
        from pem.backup import BackupSnapshot

        write_backup(self.root / "new.pemb", BackupSnapshot(replacement, 500), PASSWORD)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def child(self, phase: str) -> subprocess.Popen[str]:
        environment = os.environ.copy()
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        return subprocess.Popen(
            [
                sys.executable,
                "-m",
                "scripts.backup_crash_child",
                str(self.live),
                str(self.root / "new.pemb"),
                PASSWORD,
                phase,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=environment,
        )

    @staticmethod
    def kill(process: subprocess.Popen[str]) -> tuple[str, str]:
        if process.poll() is None:
            process.kill()
        return process.communicate(timeout=10)

    def check_relaunch(self) -> str:
        observed: list[str] = []
        for _ in range(2):
            database = Database(self.live)
            database.open()
            try:
                self.assertEqual(database.book_check(), [])
                observed.append(digest(self.live))
            finally:
                database.close()
        self.assertEqual(observed[0], observed[1])
        self.assertIn(observed[0], {self.old_hash, self.new_hash})
        return observed[0]

    def test_k4_kills_leave_all_old_or_all_new_by_content_hash(self) -> None:
        journal = Path(str(self.live) + "-journal")
        during = self.child("during")
        try:
            line = during.stdout.readline().strip()  # type: ignore[union-attr]
            self.assertTrue(line.startswith("RESTORE_PAGE"), line)
            self.assertTrue(journal.exists(), "K4 must kill with a hot restore journal")
            stdout, stderr = self.kill(during)
            self.assertEqual(stderr, "")
            self.assertNotIn("RESTORED", stdout)
            self.assertTrue(journal.exists(), "The killed restore must leave its journal for recovery")
            during_hash = self.check_relaunch()
            self.assertEqual(during_hash, self.old_hash, "Unfinished restore must roll back to the old content")

            after = self.child("after_restore")
            try:
                self.assertEqual(after.stdout.readline().strip(), "RESTORE_RETURNED")  # type: ignore[union-attr]
                stdout, stderr = self.kill(after)
                self.assertEqual(stderr, "")
                self.assertNotIn("RESTORED", stdout)
                after_hash = self.check_relaunch()
                self.assertEqual(after_hash, self.new_hash, "Returned restore must contain all new content")
                safety_hash = digest(self.root / "ledger-before-restore.db")
                self.assertEqual(safety_hash, self.old_hash)
            finally:
                self.kill(after)
        finally:
            self.kill(during)
        evidence = Path(__file__).resolve().parent.parent / ".runtime" / "k4-evidence.log"
        evidence.parent.mkdir(exist_ok=True)
        evidence.write_text(
            "K4 PASS during_kill=1 hot_journal=1 old_hash_match=1 after_return_kill=1 "
            "new_hash_match=1 safety_old_hash_match=1 clean_relaunches=4 book_checks=4\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    unittest.main()
