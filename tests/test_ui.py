from __future__ import annotations

import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

from pem.db import Database
from pem.ui import ExpenseManager
from pem.worker import LedgerWorker


class UiWriteRestartTest(unittest.TestCase):
    def test_save_button_confirms_committed_entry_and_restart_finds_it(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ledger.db"
            root = tk.Tk()
            worker = LedgerWorker(path)
            app = ExpenseManager(root, worker)
            failures: list[str] = []
            stage = 0

            def fail(message: str) -> None:
                failures.append(message)

            def drive() -> None:
                nonlocal stage
                if time.monotonic() > deadline:
                    fail("Timed out waiting for the UI workflow")
                    app.close()
                    return
                if stage == 0 and app._ready:
                    app.account_name.set("Cash")
                    app.account_kind.set("ASSET")
                    app._add_account()
                    stage = 1
                elif stage == 1 and "Cash [ASSET]" in app._account_by_label:
                    app.from_account.set("Cash [ASSET]")
                    app.to_account.set("Uncategorised spending [EXPENSE]")
                    app.payee.set("Corner Market")
                    app.entry_date.set("2026-05-03")
                    app.amount.set("45.20")
                    app.note.set("weekly")
                    app._add_entry()
                    stage = 2
                elif stage == 2 and app.status.get().startswith("Saved #"):
                    self.assertIn("Corner Market", app.status.get())
                    self.assertIn("45.20", app.status.get())
                    stage = 3
                    app.close()
                    return
                root.after(25, drive)

            deadline = time.monotonic() + 15
            with (
                patch("tkinter.messagebox.showinfo", return_value="ok"),
                patch("tkinter.messagebox.showerror", side_effect=lambda _title, message, **_kwargs: fail(message)),
            ):
                root.after(25, drive)
                root.mainloop()
            self.assertEqual(failures, [])
            self.assertEqual(stage, 3)

            database = Database(path)
            database.open()
            try:
                self.assertEqual(database.book_check(), [])
                rows = (
                    database.connection()
                    .execute(
                        "SELECT t.id, t.payee, s.amount FROM txn t JOIN split s ON s.txn_id = t.id ORDER BY s.position"
                    )
                    .fetchall()
                )
                self.assertEqual(rows, [(1, "Corner Market", -4520), (1, "Corner Market", 4520)])
            finally:
                database.close()


if __name__ == "__main__":
    unittest.main()
