from __future__ import annotations

import tempfile
import threading
import time
import tkinter as tk
import unittest
from pathlib import Path
from tkinter import ttk
from unittest.mock import patch

from pem.db import Database
from pem.entry_dialog import EntryDialog
from pem.repo import AccountRow, RegisterRow
from pem.service import EntrySplit, LedgerService, RegisterPage
from pem.ui import ExpenseManager
from pem.worker import LedgerWorker


class SplitDialogTests(unittest.TestCase):
    def test_balance_fill_and_keyboard_cancel(self) -> None:
        root = tk.Tk()
        accounts = [AccountRow(1, "ASSET", "Cash", False, False), AccountRow(2, "EXPENSE", "Food", False, False)]
        saved: list[list[EntrySplit]] = []
        dialog = EntryDialog(root, accounts, 2, lambda _date, _payee, _note, splits: saved.append(splits))
        dialog.payee.set("Shop")
        dialog.editors[0].amount.set("100")
        dialog.editors[1].amount.set("90")
        dialog.save()
        self.assertEqual(saved, [])
        self.assertIn("Out of balance", dialog.balance_label.cget("text"))
        dialog.put_rest()
        dialog.save()
        self.assertEqual(len(saved), 1)
        self.assertEqual(sum(split.amount for split in saved[0]), 0)
        self.assertEqual(saved[0][0].amount, -10_000)
        another = EntryDialog(root, accounts, 2, lambda *_args: None)
        try:
            self.assertTrue(another.window.bind_all("<Escape>"))
            another.close()
            root.update()
            self.assertFalse(another.window.winfo_exists())
        finally:
            if another.window.winfo_exists():
                another.close()
            root.destroy()


class CurrencyReopenTests(unittest.TestCase):
    def test_statement_worker_and_stale_result(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ledger.db"
            db = Database(path)
            db.open()
            db.initialise("KWD")
            LedgerService(db).add_account("Cash", "ASSET")
            db.close()
            root = tk.Tk()
            app = ExpenseManager(root, LedgerWorker(path))
            try:
                deadline = time.monotonic() + 15
                while not app._ready and time.monotonic() < deadline:
                    root.update()
                    time.sleep(0.01)
                self.assertTrue(app._ready)
                app.statement_button.invoke()
                root.update()
                window = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
                widgets = window.winfo_children()[0].winfo_children()
                amount = [w for w in widgets if isinstance(w, ttk.Entry)][1]
                result = [w for w in widgets if isinstance(w, ttk.Label)][-1]
                compare = next(w for w in widgets if isinstance(w, ttk.Button))
                amount.insert(0, "0.001")
                compare.invoke()
                while compare.instate(["disabled"]) and time.monotonic() < deadline:
                    root.update()
                    time.sleep(0.01)
                self.assertIn("0.001 KWD", result.cget("text"))
                amount.delete(0, "end")
                self.assertNotIn("KWD", result.cget("text"))
                window.destroy()
            finally:
                app.close()

    def test_reopened_currency_controls_real_entry_minor_units(self) -> None:
        for currency, text, expected in (("JPY", "123", 123), ("KWD", "1.234", 1234)):
            with self.subTest(currency=currency), tempfile.TemporaryDirectory() as temporary:
                path = Path(temporary) / "ledger.db"
                database = Database(path)
                database.open()
                try:
                    database.initialise(currency)
                    LedgerService(database).add_account("Cash", "ASSET")
                    LedgerService(database).add_account("Food", "EXPENSE")
                finally:
                    database.close()
                root = tk.Tk()
                worker = LedgerWorker(path)
                app = ExpenseManager(root, worker)
                try:
                    deadline = time.monotonic() + 10
                    while not app._ready and time.monotonic() < deadline:
                        root.update()
                        time.sleep(0.005)
                    self.assertTrue(app._ready)
                    app.from_account.set("Cash [ASSET]")
                    app.to_account.set("Food [EXPENSE]")
                    app.amount.set(text)
                    with patch.object(worker, "submit") as submit, patch.object(app, "_show_error") as error:
                        app._add_entry()
                        error.assert_not_called()
                        self.assertEqual(submit.call_args.args[0], "add_two_split_entry")
                        self.assertEqual(submit.call_args.args[-1], expected)
                finally:
                    app.close()


class ThemeKeyboardScalingTests(unittest.TestCase):
    def test_real_windows_at_three_scales_keep_controls_and_shortcuts(self) -> None:
        for scale in (1.0, 1.5, 2.0):
            with self.subTest(scale=scale), tempfile.TemporaryDirectory() as temporary:
                root = tk.Tk()
                root.tk.call("tk", "scaling", scale)
                worker = LedgerWorker(Path(temporary) / "ledger.db")
                app = ExpenseManager(root, worker)
                failures: list[str] = []

                deadline = time.monotonic() + 10

                def finish(app=app, root=root, deadline=deadline, failures=failures) -> None:
                    if not app._ready and time.monotonic() < deadline:
                        root.after(25, finish)
                        return
                    try:
                        if not app._ready:
                            failures.append("not ready")
                        else:
                            original = app.theme_name
                            app._toggle_theme()
                            self.assertNotEqual(app.theme_name, original)
                            self.assertTrue(root.bind("<Control-d>"))
                            self.assertTrue(root.bind("<Control-q>"))
                            self.assertTrue(app.register_tree.bind("<F2>"))
                            notebook = next(
                                widget for widget in root.winfo_children() if isinstance(widget, ttk.Notebook)
                            )
                            notebook.select(1)
                            root.update()
                            self.assertTrue(app.add_entry_button.winfo_ismapped())
                            self.assertTrue(app.register_tree.winfo_ismapped())
                            self.assertGreaterEqual(root.winfo_width(), 700)
                            # Two splits of one transaction can belong to the same account.
                            rows = [
                                RegisterRow(37, "2026-05-03", "Market", "Split (3)", value, -3, "typed")
                                for value in (-1, -2)
                            ]
                            app._register_loaded(RegisterPage(rows, 1, 1, 200, 2))
                            items = app.register_tree.get_children()
                            self.assertEqual(len(items), 2)
                            app.register_tree.selection_set(items[1])
                            with patch.object(app.worker, "submit") as submit:
                                app._edit_entry()
                                self.assertEqual(submit.call_args.args, ("get_entry", 37))
                    except Exception as error:
                        failures.append(f"{type(error).__name__}: {error}")
                    finally:
                        app.close()

                with patch(
                    "tkinter.messagebox.showerror",
                    side_effect=lambda _title, message, failures=failures, **_kwargs: failures.append(message),
                ):
                    root.after(25, finish)
                    root.mainloop()
                self.assertEqual(failures, [])


class RuntimeOwnershipTests(unittest.TestCase):
    def test_real_tk_callbacks_stay_on_main_and_sqlite_stays_on_ledger_thread(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            main_thread = threading.get_ident()
            database_threads: list[tuple[str, int]] = []
            tk_threads: list[int] = []

            class ObservedDatabase(Database):
                def open(self) -> None:
                    database_threads.append(("open", threading.get_ident()))
                    super().open()

                def connection(self) -> object:
                    database_threads.append(("connection", threading.get_ident()))
                    return super().connection()

                def close(self) -> None:
                    database_threads.append(("close", threading.get_ident()))
                    super().close()

            original_accounts_loaded = ExpenseManager._accounts_loaded

            def observed_accounts_loaded(app: ExpenseManager, accounts: object) -> None:
                tk_threads.append(threading.get_ident())
                original_accounts_loaded(app, accounts)  # type: ignore[arg-type]

            root = tk.Tk()
            with (
                patch("pem.worker.Database", ObservedDatabase),
                patch.object(ExpenseManager, "_accounts_loaded", observed_accounts_loaded),
            ):
                app = ExpenseManager(root, LedgerWorker(Path(temporary) / "ledger.db"))
                deadline = time.monotonic() + 10
                while not app._ready and time.monotonic() < deadline:
                    root.update()
                    time.sleep(0.005)
                self.assertTrue(app._ready)
                worker_thread = app.worker._thread.ident
                app.close()
            self.assertEqual(tk_threads, [main_thread])
            self.assertTrue({"open", "connection", "close"}.issubset({action for action, _ in database_threads}))
            self.assertTrue(database_threads)
            self.assertNotIn(main_thread, {thread for _, thread in database_threads})
            self.assertEqual({thread for _, thread in database_threads}, {worker_thread})


if __name__ == "__main__":
    unittest.main()
