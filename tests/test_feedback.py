from __future__ import annotations

import queue
import tempfile
import time
import tkinter as tk
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from pem.backup import RestoreReceipt
from pem.budgets import BudgetService
from pem.db import Database
from pem.importing import CsvProfile, ImportReceipt, ImportService
from pem.recurring import PostReceipt, RecurringRuleInput, RecurringService, RuleSplit
from pem.repo import AccountRow
from pem.reporting import ReportService, write_report
from pem.service import EntryReceipt, EntrySplit, LedgerService
from pem.ui import ExpenseManager
from pem.worker import LedgerWorker


class WriteFeedbackContractTests(unittest.TestCase):
    def test_every_ledger_write_action_has_one_named_message(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            database = Database(root / "ledger.db")
            database.open()
            messages: list[tuple[str, str]] = []

            def record(action: str, message: str, *names: str) -> None:
                for name in names:
                    self.assertIn(name, message, f"{action} omitted {name}: {message}")
                messages.append((action, message))

            try:
                database.initialise("USD")
                ledger = LedgerService(database)
                cash = ledger.add_account("Cash Wallet", "ASSET")
                record("add_account", f"Added account {cash.name}", "Cash Wallet")
                food = ledger.add_account("Groceries", "EXPENSE")
                record("rename_account", ledger.rename_account(food.id, "Food and groceries"), "Food and groceries")
                record("archive_account", ledger.archive_account(food.id), "Food and groceries")
                record("restore_account", ledger.archive_account(food.id, False), "Food and groceries")
                unused = ledger.add_account("Unused cash", "ASSET")
                record("delete_account", ledger.delete_account(unused.id), "Unused cash")

                entry = ledger.add_two_split_entry(
                    "2026-05-03", "Corner Market", "Weekly", cash.id, food.id, 4520
                )
                record("add_entry", entry.message, f"#{entry.transaction_id}", "Corner Market")
                edited = ledger.save_entry(
                    "2026-05-04",
                    "Corner Market edited",
                    "Weekly",
                    [EntrySplit(cash.id, -4520), EntrySplit(food.id, 4520)],
                    entry.transaction_id,
                )
                record("edit_entry", edited.message, f"#{entry.transaction_id}", "Corner Market edited")
                deleted = ledger.delete_entry(entry.transaction_id)
                record("delete_entry", deleted.message, f"#{entry.transaction_id}", "Corner Market edited")

                record(
                    "set_budget",
                    BudgetService(database).set_budget(food.id, "2026-05", 40000, "ALL", "FROM_NOW"),
                    "Food and groceries",
                    "May 2026",
                )
                recurring = RecurringService(database)
                splits = (RuleSplit(cash.id, -1000), RuleSplit(food.id, 1000))
                rule = recurring.add_rule(
                    RecurringRuleInput(
                        "Weekly food",
                        "WEEK",
                        1,
                        "2026-05-03",
                        False,
                        None,
                        "Food shop",
                        "",
                        splits,
                    )
                )
                record("add_rule", rule.message, "Weekly food")
                record("update_amounts", recurring.update_amounts(rule.rule_id, "Food shop", "", splits), "Weekly food")
                changed = recurring.change_schedule(
                    rule.rule_id,
                    RecurringRuleInput(
                        "Monthly food",
                        "MONTH",
                        1,
                        "2026-05-03",
                        False,
                        None,
                        "Food shop",
                        "",
                        splits,
                    ),
                )
                record("change_schedule", changed.message, "Weekly food", "Monthly food")
                posted = recurring.post_due([(changed.rule_id, 0)], today=date(2026, 5, 3))
                record("post_due", posted.message, "Monthly food")
                skipped = recurring.skip_due([(changed.rule_id, 1)], today=date(2026, 6, 3))
                record("skip_due", skipped, "Monthly food")
                record("end_rule", recurring.end_rule(changed.rule_id), "Monthly food")

                statement = root / "statement-may.csv"
                statement.write_text("2026-05-07,-9.99,Unique Import Shop,REF-UNIQUE-1\n", encoding="utf-8")
                imported = ImportService(database).import_file(statement, cash.id, CsvProfile(reference_column=3))
                record("commit_import", imported.message, "statement-may.csv", "Added 1")
                report = ReportService(database).monthly_report("2026-05", include_charts=False)
                record("save_report", write_report(root / "may.html", report), "May 2026")

                expected = {
                    "add_account",
                    "rename_account",
                    "archive_account",
                    "restore_account",
                    "delete_account",
                    "add_entry",
                    "edit_entry",
                    "delete_entry",
                    "set_budget",
                    "add_rule",
                    "update_amounts",
                    "change_schedule",
                    "post_due",
                    "skip_due",
                    "end_rule",
                    "commit_import",
                    "save_report",
                }
                self.assertEqual({action for action, _message in messages}, expected)
                self.assertEqual(len(messages), len(expected))
                self.assertEqual(len(messages), len(set(messages)))
                self.assertEqual(database.book_check(), [])
            finally:
                database.close()

    def test_worker_feedback_is_exactly_once_and_after_commit(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ledger.db"
            with patch("pem.worker.Database", lambda database_path: Database(database_path, after_commit_delay=0.20)):
                worker = LedgerWorker(path)
                worker.start()
                messages: list[str] = []
                try:
                    worker.submit(
                        "add_account",
                        "Committed Cash",
                        "ASSET",
                        on_success=lambda account: messages.append(f"Added account {account.name}"),
                        on_error=lambda error: self.fail(str(error)),
                    )
                    time.sleep(0.05)
                    self.assertEqual(messages, [])
                    response = worker.responses.get(timeout=5)
                    self.assertIsNone(response.error)
                    self.assertEqual(messages, [])
                    response.job.on_success(response.result)
                    self.assertEqual(messages, ["Added account Committed Cash"])
                    with self.assertRaises(queue.Empty):
                        worker.responses.get_nowait()
                finally:
                    worker.close()
            database = Database(path)
            database.open()
            try:
                self.assertEqual(database.connection().execute("SELECT COUNT(*) FROM account").fetchone()[0], 4)
            finally:
                database.close()


class FileFeedbackAndPendingGuardTests(unittest.TestCase):
    def test_every_file_write_feedback_is_named_once_and_controls_resume(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = tk.Tk()
            app = ExpenseManager(root, LedgerWorker(Path(temporary) / "ledger.db"))
            messages: list[tuple[str, str]] = []
            try:
                deadline = time.monotonic() + 10
                while not app._ready and time.monotonic() < deadline:
                    root.update()
                    time.sleep(0.005)
                self.assertTrue(app._ready)
                with patch(
                    "tkinter.messagebox.showinfo",
                    side_effect=lambda title, message, **_kwargs: messages.append((title, message)),
                ):
                    app.add_account_button.configure(state="disabled")
                    app._account_added(AccountRow(90, "ASSET", "Named Cash", False, False))
                    app.rename_button.configure(state="disabled")
                    app.archive_button.configure(state="disabled")
                    app.delete_account_button.configure(state="disabled")
                    app._account_feedback("Renamed account Named Cash to Wallet")

                    app._set_entry_write_pending(True)
                    self.assertEqual(str(app.add_entry_button.cget("state")), "disabled")
                    app._entry_added(EntryReceipt(1, "Saved #1: Corner Market, 4.52 on 3 May 2026"))
                    self.assertFalse(app._entry_write_pending)
                    self.assertEqual(str(app.add_entry_button.cget("state")), "normal")

                    app._import_pending = True
                    app.import_button.configure(state="disabled")
                    app._import_added(ImportReceipt("Added 1 from statement-may.csv", 1, 0, 0, 0, (1,)))
                    self.assertFalse(app._import_pending)

                    app._set_budget_pending(True)
                    app._budget_feedback("Groceries: 400.00 from May 2026, all remaining carries over")
                    self.assertFalse(app._budget_pending)

                    app._set_recurring_pending(True)
                    app._posted_due(PostReceipt("Posted 1 entry: Rent", (2,)))
                    self.assertFalse(app._recurring_pending)
                    app._recurring_feedback("Skipped 1 recurring entry: Rent")

                    app._report_export_pending = True
                    app.save_report_button.configure(state="disabled")
                    app._report_saved("Saved report for May 2026")
                    self.assertFalse(app._report_export_pending)

                    app._set_backup_pending(True)
                    app._backup_saved(Path("may.pemb"), 3)
                    self.assertFalse(app._backup_pending)
                    app._set_restore_pending(True)
                    app._restored(Path("may.pemb"), RestoreReceipt(3, "USD", 2))
                    self.assertFalse(app._restore_pending)
                    app._set_backup_pending(True)
                    app._safety_deleted("Deleted safety copy ledger-before-restore.db")
                    self.assertFalse(app._backup_pending)

                expected_text = (
                    "Added account Named Cash",
                    "Renamed account Named Cash to Wallet",
                    "Saved #1: Corner Market",
                    "statement-may.csv",
                    "Groceries: 400.00",
                    "Posted 1 entry: Rent",
                    "Skipped 1 recurring entry: Rent",
                    "Saved report for May 2026",
                    "Backup checked and saved: may.pemb, 3 entries",
                    "Restored 3 entries from may.pemb",
                    "Deleted safety copy ledger-before-restore.db",
                )
                self.assertEqual(len(messages), len(expected_text))
                for (title, message), expected in zip(messages, expected_text, strict=True):
                    self.assertTrue(title)
                    self.assertIn(expected, message)
                self.assertEqual(str(app.file_menu.entrycget("Back up ledger…", "state")), "normal")
                self.assertEqual(str(app.file_menu.entrycget("Restore ledger…", "state")), "normal")
                self.assertEqual(str(app.add_account_button.cget("state")), "normal")
                self.assertEqual(str(app.rename_button.cget("state")), "normal")
                self.assertEqual(str(app.archive_button.cget("state")), "normal")
                self.assertEqual(str(app.delete_account_button.cget("state")), "normal")
            finally:
                app.close()


if __name__ == "__main__":
    unittest.main()
