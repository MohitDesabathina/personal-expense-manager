from __future__ import annotations

import csv
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

from pem.db import Database
from pem.import_dialog import ImportDialog
from pem.importing import CsvDocument, ImportPreview, ImportPreviewRow
from pem.ui import ExpenseManager
from pem.worker import LedgerWorker


class ImportWorkflowTests(unittest.TestCase):
    def test_real_tk_profile_preview_commit_and_register_origin(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root_path = Path(temporary)
            csv_path = root_path / "statement-may.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as stream:
                csv.writer(stream).writerow(("2026-05-03", "-45.20", "Corner Market"))
            ledger_path = root_path / "ledger.db"
            root = tk.Tk()
            worker = LedgerWorker(ledger_path)
            app = ExpenseManager(root, worker)
            failures: list[str] = []
            messages: list[str] = []
            started = False
            account_started = False
            committed = False
            deadline = time.monotonic() + 25

            def finish() -> None:
                nonlocal started, account_started, committed
                try:
                    if time.monotonic() >= deadline:
                        failures.append("Timed out during real import workflow")
                        app.close()
                        return
                    if not app._ready:
                        root.after(25, finish)
                        return
                    if not app.register_account.get():
                        if not account_started:
                            account_started = True
                            app.account_name.set("Cash")
                            app.account_kind.set("ASSET")
                            app._add_account()
                        root.after(25, finish)
                        return
                    if not started:
                        started = True
                        app._new_import()
                    elif app.import_profile_dialog is not None:
                        app.import_profile_dialog.save()
                    elif (
                        app.import_dialog is not None
                        and not committed
                        and str(app.import_dialog.import_button.cget("state")) != "disabled"
                    ):
                        row = app.import_dialog.preview.rows[0]
                        self.assertEqual(row.display_date, "3 May 2026")
                        self.assertEqual(row.status, "NEW")
                        committed = True
                        app.import_dialog.commit()
                    elif messages:
                        app.close()
                        return
                    root.after(25, finish)
                except Exception as error:
                    failures.append(f"{type(error).__name__}: {error}")
                    app.close()

            with (
                patch("tkinter.filedialog.askopenfilename", return_value=str(csv_path)),
                patch(
                    "tkinter.messagebox.showinfo",
                    side_effect=lambda title, message, **_kwargs: (
                        messages.append(message) if title == "Import complete" else None
                    ),
                ),
                patch(
                    "tkinter.messagebox.showerror",
                    side_effect=lambda _title, message, **_kwargs: failures.append(message),
                ),
            ):
                root.after(25, finish)
                root.mainloop()
            self.assertEqual(failures, [])
            self.assertTrue(committed)
            self.assertEqual(len(messages), 1)
            self.assertIn("Added 1", messages[0])
            self.assertIn("statement-may.csv", messages[0])
            database = Database(ledger_path)
            database.open()
            try:
                register = (
                    database.connection()
                    .execute(
                        "SELECT t.payee, s.amount FROM txn t JOIN split s ON s.txn_id = t.id WHERE t.source = 'IMPORT'"
                    )
                    .fetchall()
                )
                self.assertIn(("Corner Market", -4520), register)
                observed = (
                    database.connection()
                    .execute(
                        "SELECT f.file_name, r.first_line_no FROM import_row r "
                        "JOIN import_file f ON f.id = r.first_file_id"
                    )
                    .fetchone()
                )
                self.assertEqual(observed, ("statement-may.csv", 1))
                self.assertIsNotNone(database.connection().execute("SELECT account_id FROM import_profile").fetchone())
                self.assertEqual(database.book_check(), [])
            finally:
                database.close()
    def test_large_preview_is_rendered_in_event_loop_batches_without_losing_rows(self) -> None:
        root = tk.Tk()
        rows = tuple(
            ImportPreviewRow(
                line=index,
                on_date="2026-05-03",
                display_date="3 May 2026",
                amount=-100,
                bank_text=f"Shop {index}",
                reference=f"REF-{index}",
                status="NEW",
                key=f"key-{index}",
                candidates=(),
            )
            for index in range(1, 5001)
        )
        document = CsvDocument("large.csv", "0" * 64, (), ())
        with patch("pem.import_dialog.format_amount", side_effect=AssertionError("eager preview formatting")):
            dialog = ImportDialog(root, document, ImportPreview(rows, ()), [], 2, lambda _request: None, lambda: None)
        try:
            self.assertLess(len(dialog.tree.get_children()), 5000)
            deadline = time.monotonic() + 15
            while len(dialog.tree.get_children()) < 5000 and time.monotonic() < deadline:
                root.update()
                time.sleep(0.002)
            self.assertEqual(len(dialog.tree.get_children()), 5000)
            self.assertEqual(dialog.tree.item("5000", "values")[2], "Shop 5000")
        finally:
            dialog.close()
            root.destroy()


if __name__ == "__main__":
    unittest.main()
