from __future__ import annotations

import gc
import sys
import tempfile
import threading
import time
import tkinter as tk
import traceback
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from pem.db import Database
from pem.service import LedgerService
from pem.ui import ExpenseManager
from pem.worker import LedgerWorker


class ReportWorkflowTests(unittest.TestCase):
    def test_real_tk_generate_charts_and_unencrypted_html_export(self) -> None:
        gc.collect()  # Finalize earlier Tk test cycles on the main thread, never inside the chart worker.
        with tempfile.TemporaryDirectory() as temporary:
            root_path = Path(temporary)
            ledger_path = root_path / "ledger.db"
            database = Database(ledger_path)
            database.open()
            database.initialise()
            ledger = LedgerService(database)
            cash = ledger.add_account("Cash", "ASSET")
            category = ledger.add_account('Food <&> "$literal$"', "EXPENSE")
            month = date.today().strftime("%Y-%m")
            ledger.add_two_split_entry(f"{month}-15", "Shop", "", cash.id, category.id, 12345)
            database.close()

            destination = root_path / "report with spaces.html"
            root = tk.Tk()
            worker = LedgerWorker(ledger_path)
            app = ExpenseManager(root, worker)
            failures: list[str] = []
            messages: list[tuple[str, str]] = []
            dialog_titles: list[str] = []
            stage = 0
            deadline = time.monotonic() + 35

            def choose_file(**kwargs: object) -> str:
                dialog_titles.append(str(kwargs.get("title", "")))
                return str(destination)

            def finish() -> None:
                nonlocal stage
                try:
                    if time.monotonic() >= deadline:
                        failures.append(f"Timed out during report workflow at stage {stage}")
                        frames = sys._current_frames()
                        for thread in threading.enumerate():
                            if thread.name.startswith("pem-") and thread.ident in frames:
                                stack = "".join(traceback.format_stack(frames[thread.ident]))
                                failures.append(f"{thread.name}:\n{stack}")
                        Path(".runtime/report-ui-timeout.log").write_text("\n\n".join(failures), encoding="utf-8")
                        app.close()
                        return
                    if not app._ready:
                        root.after(25, finish)
                        return
                    if stage == 0:
                        self.assertEqual(str(app.save_report_button.cget("state")), "disabled")
                        app.report_month.set(month)
                        app._load_report()
                        stage = 1
                    elif stage == 1 and app.current_report is not None and not app._report_pending:
                        self.assertEqual(app.current_report.identity_difference, 0)
                        self.assertEqual(app.current_report.spending, 12345)
                        self.assertEqual(len(app.report_chart_images), 2)
                        self.assertEqual(str(app.save_report_button.cget("state")), "normal")
                        app._save_report()
                        stage = 2
                    elif stage == 2 and destination.exists() and not app._report_export_pending:
                        app.close()
                        return
                    root.after(25, finish)
                except Exception as error:
                    failures.append(f"Stage {stage}: {type(error).__name__}: {error}")
                    app.close()

            with (
                patch("tkinter.filedialog.asksaveasfilename", side_effect=choose_file),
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
            self.assertEqual(stage, 2)
            self.assertTrue(any("not encrypted" in title for title in dialog_titles))
            self.assertTrue(any(title == "Report saved" and "Saved report for" in text for title, text in messages))
            exported = destination.read_text(encoding="utf-8")
            self.assertIn("Food &lt;&amp;&gt;", exported)
            self.assertNotIn('Food <&> "$literal$"', exported)
            self.assertEqual(exported.count("data:image/png;base64,"), 2)
            self.assertFalse(Path(str(destination) + ".part").exists())

            database = Database(ledger_path)
            database.open()
            try:
                self.assertEqual(database.book_check(), [])
            finally:
                database.close()


if __name__ == "__main__":
    unittest.main()
