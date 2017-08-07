from __future__ import annotations

import gc
import tempfile
import time
import tkinter as tk
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

from test_db import create_ledger, damage_account_page

from pem.backup import BackupDocument, BackupService
from pem.db import Database
from pem.service import LedgerService
from pem.ui import ExpenseManager
from pem.worker import LedgerWorker

PASSWORD = "correct horse battery staple"


class BackupWorkflowTests(unittest.TestCase):
    def test_real_tk_backup_restore_named_feedback_and_safety_copy(self) -> None:
        gc.collect()
        with tempfile.TemporaryDirectory() as temporary:
            root_path = Path(temporary)
            ledger_path = root_path / "ledger.db"
            database = Database(ledger_path)
            database.open()
            database.initialise()
            ledger = LedgerService(database)
            cash = ledger.add_account("Cash", "ASSET")
            food = ledger.add_account("Food", "EXPENSE")
            ledger.add_two_split_entry("2026-05-03", "Before backup", "", cash.id, food.id, 12345)
            database.close()

            destination = root_path / "may.pemb"
            root = tk.Tk()
            worker = LedgerWorker(ledger_path)
            app = ExpenseManager(root, worker)
            failures: list[str] = []
            messages: list[tuple[str, str]] = []
            stage = 0
            deadline = time.monotonic() + 45

            def finish() -> None:
                nonlocal stage
                try:
                    if time.monotonic() >= deadline:
                        failures.append(f"Timed out during backup workflow at stage {stage}")
                        app.close()
                        return
                    if not app._ready:
                        root.after(25, finish)
                        return
                    if stage == 0:
                        app._new_backup()
                        self.assertIsNotNone(app.backup_dialog)
                        app.backup_dialog.password.set(PASSWORD)
                        app.backup_dialog.confirmation.set(PASSWORD)
                        app.backup_dialog.save()
                        stage = 1
                    elif stage == 1 and destination.exists() and not app._backup_pending:
                        self.assertTrue(
                            any("Backup checked and saved: may.pemb, 1 entries" in text for _, text in messages)
                        )
                        app.from_account.set("Cash [ASSET]")
                        app.to_account.set("Food [EXPENSE]")
                        app.payee.set("After backup")
                        app.entry_date.set("2026-05-04")
                        app.amount.set("9.99")
                        app._add_entry()
                        stage = 2
                    elif stage == 2 and app.status.get().startswith("Saved #2"):
                        app._new_restore()
                        self.assertIsNotNone(app.restore_dialog)
                        app.restore_dialog.password.set(PASSWORD)
                        app.restore_dialog.save()
                        stage = 3
                    elif stage == 3 and not app._restore_pending and any(
                        text.startswith("Restored 1 entries from may.pemb") for _, text in messages
                    ):
                        app.close()
                        return
                    root.after(25, finish)
                except Exception as error:
                    failures.append(f"Stage {stage}: {type(error).__name__}: {error}")
                    app.close()

            with (
                patch("tkinter.filedialog.asksaveasfilename", return_value=str(destination)),
                patch("tkinter.filedialog.askopenfilename", return_value=str(destination)),
                patch(
                    "tkinter.messagebox.showinfo",
                    side_effect=lambda title, message, **_kwargs: messages.append((title, message)),
                ),
                patch(
                    "tkinter.messagebox.showerror",
                    side_effect=lambda _title, message, **_kwargs: failures.append(message),
                ),
            ):
                root.after(25, finish)
                root.mainloop()
            self.assertEqual(failures, [])
            self.assertEqual(stage, 3)
            self.assertTrue(
                any(
                    "Restored 1 entries from may.pemb. Your previous ledger was kept as "
                    "ledger-before-restore.db" in text
                    for _, text in messages
                )
            )
            self.assertFalse((root_path / "app.log").read_text(encoding="utf-8").find(PASSWORD) >= 0)

            database = Database(ledger_path)
            database.open()
            try:
                self.assertEqual(database.book_check(), [])
                self.assertEqual(database.connection().execute("SELECT COUNT(*) FROM txn").fetchone()[0], 1)
                self.assertEqual(database.connection().execute("SELECT payee FROM txn").fetchone()[0], "Before backup")
            finally:
                database.close()
            safety = Database(root_path / "ledger-before-restore.db")
            safety.open()
            try:
                self.assertEqual(safety.connection().execute("SELECT COUNT(*) FROM txn").fetchone()[0], 2)
            finally:
                safety.close()


class DamagedLedgerRecoveryTests(unittest.TestCase):
    def test_real_tk_recovery_restores_checked_backup_into_a_new_file(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root_path = Path(temporary)
            damaged_path = root_path / "ledger.db"
            database = create_ledger(damaged_path)
            ledger = LedgerService(database)
            for index in range(20):
                ledger.add_account(f"Padding {index}", "ASSET")
            cash = ledger.add_account("Cash", "ASSET")
            food = ledger.add_account("Food", "EXPENSE")
            ledger.add_two_split_entry("2026-05-03", "Recovered purchase", "", cash.id, food.id, 12345)
            document = BackupDocument(BackupService(database).snapshot().data, 1)
            database.close()
            damaged = damage_account_page(damaged_path)
            recovered_path = root_path / "ledger-recovered.db"

            root = tk.Tk()
            app = ExpenseManager(root, LedgerWorker(damaged_path))
            failures: list[str] = []
            messages: list[str] = []
            stage = 0

            def deliver_document(
                _path: Path,
                _password: str,
                *,
                on_success: Callable[[BackupDocument], None],
                on_error: Callable[[Exception], None],
            ) -> None:
                del on_error
                on_success(document)

            def drive() -> None:
                nonlocal stage
                if time.monotonic() > deadline:
                    failures.append(
                        f"Recovery timed out at stage {stage}: ready={app._ready}, "
                        f"path={app.worker.path}, status={app.status.get()}"
                    )
                    app.close()
                    return
                if stage == 0 and app.restore_dialog is not None:
                    app.restore_dialog.password.set(PASSWORD)
                    app.restore_dialog.save()
                    stage = 1
                elif stage == 1 and app._ready and app.worker.path == recovered_path:
                    stage = 2
                    app.close()
                    return
                root.after(25, drive)

            deadline = time.monotonic() + 15
            with (
                patch("tkinter.messagebox.askyesno", return_value=True),
                patch("tkinter.messagebox.showinfo", side_effect=lambda _title, text, **_kwargs: messages.append(text)),
                patch(
                    "tkinter.messagebox.showerror",
                    side_effect=lambda _title, text, **_kwargs: failures.append(text),
                ),
                patch("tkinter.filedialog.askopenfilename", return_value=str(root_path / "backup.pemb")),
                patch("tkinter.filedialog.asksaveasfilename", return_value=str(recovered_path)),
                patch.object(app.backup_file_worker, "submit_read", side_effect=deliver_document),
            ):
                root.after(25, drive)
                root.mainloop()
            self.assertEqual(failures, [])
            self.assertEqual(stage, 2)
            self.assertEqual(damaged_path.read_bytes(), damaged)
            self.assertTrue(any("ledger-recovered.db" in message for message in messages))

            recovered = Database(recovered_path)
            recovered.open()
            try:
                self.assertEqual(recovered.book_check(), [])
                payee = recovered.connection().execute("SELECT payee FROM txn").fetchone()[0]
                self.assertEqual(payee, "Recovered purchase")
            finally:
                recovered.close()


if __name__ == "__main__":
    unittest.main()
