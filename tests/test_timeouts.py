from __future__ import annotations

import multiprocessing
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

from stall_helpers import controlled_backup_read, controlled_backup_write, controlled_csv

from pem.backup import BackupSnapshot, read_backup
from pem.backup_worker import BackupFileWorker
from pem.db import Database
from pem.file_process import FileOperationTimeout
from pem.file_worker import CsvFileWorker
from pem.importing import CsvProfile
from pem.service import LedgerService
from pem.ui import ExpenseManager
from pem.worker import LedgerWorker

PRIVATE_PATH = "private-timeout-path-sentinel"
PRIVATE_PASSWORD = "private-timeout-password-sentinel"
PRIVATE_CONTENT = "private-timeout-content-sentinel"


def snapshot_with_private_entry(path: Path) -> BackupSnapshot:
    database = Database(path)
    database.open()
    try:
        database.initialise()
        ledger = LedgerService(database)
        cash = ledger.add_account("Cash", "ASSET")
        food = ledger.add_account("Food", "EXPENSE")
        ledger.add_two_split_entry("2026-05-03", PRIVATE_CONTENT, "private note", cash.id, food.id, 12345)
        from pem.backup import BackupService

        return BackupService(database).snapshot()
    finally:
        database.close()


class FileTimeoutTests(unittest.TestCase):
    def test_csv_stall_times_out_without_total_cpu_limit_then_recovers_with_private_free_logs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            ledger = root / f"{PRIVATE_PATH}.db"
            worker = CsvFileWorker(ledger, file_deadline=0.05, read_operation=controlled_csv)
            worker.start()
            try:
                worker.submit(
                    root / "stall.csv",
                    CsvProfile(),
                    2,
                    on_success=lambda _document: None,
                    on_error=lambda _error: None,
                )
                stalled = worker.responses.get(timeout=10)
                self.assertIsInstance(stalled.error, FileOperationTimeout)
                self.assertNotIn(str(root), str(stalled.error))

                slow_cpu = root / "slow-cpu.csv"
                slow_cpu.write_text(f"2026-05-03,-1.00,{PRIVATE_CONTENT}\n", encoding="utf-8")
                worker.submit(
                    slow_cpu,
                    CsvProfile(),
                    2,
                    on_success=lambda _document: None,
                    on_error=lambda _error: None,
                )
                progressing = worker.responses.get(timeout=10)
                self.assertIsNone(progressing.error)
                self.assertEqual(progressing.document.rows[0].bank_text, PRIVATE_CONTENT)

                worker.submit(
                    slow_cpu,
                    CsvProfile(),
                    2,
                    on_success=lambda _document: None,
                    on_error=lambda _error: None,
                )
                recovered = worker.responses.get(timeout=10)
                self.assertIsNone(recovered.error)
            finally:
                worker.close()
            self.assertFalse(worker._thread.is_alive())
            self.assertEqual(multiprocessing.active_children(), [])
            log = (root / "app.log").read_text(encoding="utf-8")
            self.assertIn('"error_type": "FileOperationTimeout"', log)
            self.assertIn('"result": "ok"', log)
            for marker in (PRIVATE_PATH, PRIVATE_CONTENT, str(root)):
                self.assertNotIn(marker, log)

    def test_backup_save_read_stalls_preserve_data_cleanup_and_recover(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            ledger_path = root / f"{PRIVATE_PATH}.db"
            snapshot = snapshot_with_private_entry(ledger_path)
            before = ledger_path.read_bytes()
            worker = BackupFileWorker(
                ledger_path,
                file_deadline=0.5,
                write_operation=controlled_backup_write,
                read_operation=controlled_backup_read,
            )
            worker.start()
            stalled_backup = root / "stall-save.pemb"
            stalled_backup.write_bytes(b"prior encrypted backup")
            try:
                worker.submit_backup(
                    stalled_backup,
                    snapshot,
                    PRIVATE_PASSWORD,
                    on_success=lambda _entries: None,
                    on_error=lambda _error: None,
                )
                save_timeout = worker.responses.get(timeout=10)
                self.assertIsInstance(save_timeout.error, FileOperationTimeout)
                self.assertEqual(stalled_backup.read_bytes(), b"prior encrypted backup")
                self.assertFalse(Path(str(stalled_backup) + ".part").exists())
                self.assertEqual(ledger_path.read_bytes(), before)

                destination = root / "working.pemb"
                worker.submit_backup(
                    destination,
                    snapshot,
                    PRIVATE_PASSWORD,
                    on_success=lambda _entries: None,
                    on_error=lambda _error: None,
                )
                saved = worker.responses.get(timeout=15)
                self.assertIsNone(saved.error)
                self.assertEqual(saved.result, 1)
                encrypted = destination.read_bytes()
                self.assertNotIn(PRIVATE_PASSWORD.encode(), encrypted)
                self.assertNotIn(PRIVATE_CONTENT.encode(), encrypted)

                stalled_read = root / "stall-read.pemb"
                stalled_read.write_bytes(encrypted)
                worker.submit_read(
                    stalled_read,
                    PRIVATE_PASSWORD,
                    on_success=lambda _document: None,
                    on_error=lambda _error: None,
                )
                read_timeout = worker.responses.get(timeout=10)
                self.assertIsInstance(read_timeout.error, FileOperationTimeout)
                self.assertEqual(stalled_read.read_bytes(), encrypted)
                self.assertEqual(ledger_path.read_bytes(), before)

                worker.submit_read(
                    destination,
                    PRIVATE_PASSWORD,
                    on_success=lambda _document: None,
                    on_error=lambda _error: None,
                )
                restored_read = worker.responses.get(timeout=15)
                self.assertIsNone(restored_read.error)
                self.assertEqual(restored_read.result.data, snapshot.data)
                self.assertEqual(read_backup(destination, PRIVATE_PASSWORD).entries, 1)
            finally:
                worker.close()
            self.assertFalse(worker._thread.is_alive())
            self.assertEqual(multiprocessing.active_children(), [])
            log = (root / "app.log").read_text(encoding="utf-8")
            self.assertEqual(log.count('"error_type": "FileOperationTimeout"'), 2)
            self.assertIn('"action": "save_backup"', log)
            self.assertIn('"action": "read_backup"', log)
            for marker in (PRIVATE_PATH, PRIVATE_CONTENT, PRIVATE_PASSWORD, str(root)):
                self.assertNotIn(marker, log)


class TimeoutPresentationTests(unittest.TestCase):
    def test_tk_timeout_is_named_actionable_and_restores_pending_controls(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = tk.Tk()
            app = ExpenseManager(root, LedgerWorker(Path(temporary) / "ledger.db"))
            errors: list[tuple[str, str]] = []
            try:
                deadline = time.monotonic() + 10
                while not app._ready and time.monotonic() < deadline:
                    root.update()
                    time.sleep(0.005)
                self.assertTrue(app._ready)
                with patch(
                    "tkinter.messagebox.showerror",
                    side_effect=lambda title, message, **_kwargs: errors.append((title, message)),
                ):
                    app._set_backup_pending(True)
                    app._backup_failed(FileOperationTimeout())
                    self.assertFalse(app._backup_pending)
                    self.assertEqual(str(app.file_menu.entrycget("Back up ledger…", "state")), "normal")

                    app._set_restore_pending(True)
                    app._restore_failed(FileOperationTimeout())
                    self.assertFalse(app._restore_pending)
                    self.assertEqual(str(app.add_entry_button.cget("state")), "normal")

                    app._import_pending = True
                    app.import_button.configure(state="disabled")
                    app._import_failed(FileOperationTimeout())
                    self.assertFalse(app._import_pending)
                    self.assertEqual(str(app.import_button.cget("state")), "normal")
                self.assertEqual(len(errors), 3)
                for title, message in errors:
                    self.assertEqual(title, "File drive not responding")
                    self.assertIn("Reconnect the drive or choose another file", message)
                    self.assertIn("Your ledger was not changed", message)
                    self.assertIn("A backup save may already have completed", message)
                    self.assertNotIn(PRIVATE_PATH, message)
                    self.assertNotIn(PRIVATE_PASSWORD, message)
            finally:
                app.close()


if __name__ == "__main__":
    unittest.main()
