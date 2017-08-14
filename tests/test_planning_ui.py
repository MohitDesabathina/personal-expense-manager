from __future__ import annotations

import tempfile
import time
import tkinter as tk
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from pem.db import Database
from pem.service import LedgerService
from pem.ui import ExpenseManager
from pem.worker import LedgerWorker


class PlanningWorkflowTests(unittest.TestCase):
    def test_real_tk_budget_and_complete_recurring_workflow(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            ledger_path = Path(temporary) / "ledger.db"
            database = Database(ledger_path)
            database.open()
            database.initialise()
            ledger = LedgerService(database)
            cash = ledger.add_account("Cash", "ASSET")
            housing = ledger.add_account("Housing", "EXPENSE")
            database.close()

            root = tk.Tk()
            worker = LedgerWorker(ledger_path)
            app = ExpenseManager(root, worker)
            failures: list[str] = []
            messages: list[tuple[str, str]] = []
            stage = 0
            old_rule_id = 0
            new_rule_id = 0
            month = date.today().strftime("%Y-%m")
            anchor = (date.today() - timedelta(days=1)).isoformat()
            deadline = time.monotonic() + 40

            def finish() -> None:
                nonlocal stage, old_rule_id, new_rule_id
                try:
                    if time.monotonic() >= deadline:
                        failures.append(f"Timed out during planning workflow at stage {stage}")
                        app.close()
                        return
                    if not app._ready or not app.budget_rows:
                        root.after(25, finish)
                        return
                    if stage == 0:
                        app.budget_month.set(month)
                        app._load_budget()
                        app.budget_tree.selection_set(str(housing.id))
                        app._set_budget()
                        stage = 1
                    elif stage == 1 and app.budget_dialog is not None:
                        app.budget_dialog.amount.set("100.00")
                        app.budget_dialog.mode.set("ALL")
                        app.budget_dialog.scope.set("THIS_MONTH")
                        app.budget_dialog.save()
                        stage = 2
                    elif stage == 2 and app.budget_rows[0].amount == 10000 and not app._budget_pending:
                        self.assertEqual(app.budget_rows[0].available, 10000)
                        self.assertTrue(
                            any(title == "Budget" and "Housing: 100.00" in text for title, text in messages)
                        )
                        app._add_rule()
                        stage = 3
                    elif stage == 3 and app.recurring_dialog is not None:
                        dialog = app.recurring_dialog
                        dialog.name.set("Rent")
                        dialog.unit.set("DAY")
                        dialog.anchor.set(anchor)
                        dialog.payee.set("Landlord")
                        dialog.editors[0].amount.set("100.00")
                        dialog.editors[1].account.set("Housing [EXPENSE]")
                        dialog.editors[1].amount.set("100.00")
                        dialog.save()
                        stage = 4
                    elif stage == 4 and app.recurring_rules and not app._recurring_pending:
                        rule = next(rule for rule in app.recurring_rules if rule.name == "Rent")
                        old_rule_id = rule.id
                        app.recurring_tree.selection_set(str(old_rule_id))
                        app._edit_rule_amounts()
                        stage = 5
                    elif stage == 5 and app.recurring_dialog is not None:
                        dialog = app.recurring_dialog
                        self.assertEqual(str(dialog.schedule_widgets[0].cget("state")), "disabled")
                        dialog.payee.set("Landlord updated")
                        dialog.editors[0].amount.set("120.00")
                        dialog.editors[1].amount.set("120.00")
                        dialog.save()
                        stage = 6
                    elif stage == 6 and app.status.get() == "Changed amounts for Rent" and not app._recurring_pending:
                        app.recurring_tree.selection_set(str(old_rule_id))
                        app._change_rule_schedule()
                        stage = 7
                    elif stage == 7 and app.recurring_dialog is not None:
                        app.recurring_dialog.name.set("Rent revised")
                        app.recurring_dialog.save()
                        stage = 8
                    elif stage == 8 and any(rule.name == "Rent revised" for rule in app.recurring_rules):
                        new_rule_id = next(rule.id for rule in app.recurring_rules if rule.name == "Rent revised")
                        due_ids = {f"{item.rule_id}:{item.k}" for item in app.due_page.items}
                        if f"{new_rule_id}:0" not in due_ids or f"{new_rule_id}:1" not in due_ids:
                            root.after(25, finish)
                            return
                        app.due_tree.selection_set(f"{new_rule_id}:0")
                        app._post_due()
                        stage = 9
                    elif stage == 9 and app.status.get().startswith("Posted 1 entry: Rent revised"):
                        if not app.due_tree.exists(f"{new_rule_id}:1"):
                            root.after(25, finish)
                            return
                        app.due_tree.selection_set(f"{new_rule_id}:1")
                        app._skip_due()
                        stage = 10
                    elif (
                        stage == 10
                        and app.status.get() == "Skipped 1 recurring entry: Rent revised"
                        and not app._recurring_pending
                    ):
                        app.recurring_tree.selection_set(str(new_rule_id))
                        app._end_rule()
                        stage = 11
                    elif stage == 11 and app.status.get() == "Ended recurring rule Rent revised":
                        app.close()
                        return
                    root.after(25, finish)
                except Exception as error:
                    failures.append(f"Stage {stage}: {type(error).__name__}: {error}")
                    app.close()

            with (
                patch(
                    "tkinter.messagebox.showinfo",
                    side_effect=lambda title, message, **_kwargs: messages.append((title, message)),
                ),
                patch(
                    "tkinter.messagebox.showerror",
                    side_effect=lambda _title, message, **_kwargs: failures.append(message),
                ),
                patch("tkinter.messagebox.askyesno", return_value=True),
            ):
                root.after(25, finish)
                root.mainloop()
            self.assertEqual(failures, [])
            self.assertEqual(stage, 11)
            self.assertNotEqual(old_rule_id, 0)
            self.assertNotEqual(new_rule_id, 0)

            database = Database(ledger_path)
            database.open()
            try:
                connection = database.connection()
                self.assertEqual(
                    connection.execute(
                        "SELECT amount, rollover FROM budget WHERE category_id = ? AND from_month = ?",
                        (housing.id, month),
                    ).fetchone(),
                    (10000, "ALL"),
                )
                following = connection.execute(
                    "SELECT amount, rollover FROM budget WHERE category_id = ? AND from_month > ?",
                    (housing.id, month),
                ).fetchone()
                self.assertEqual(following, (None, None))
                self.assertEqual(connection.execute("SELECT ended FROM recurring ORDER BY id").fetchall(), [(1,), (1,)])
                self.assertEqual(
                    connection.execute(
                        "SELECT k, state, txn_id IS NOT NULL FROM recurring_done WHERE rule_id = ? ORDER BY k",
                        (new_rule_id,),
                    ).fetchall(),
                    [(0, "POSTED", 1), (1, "SKIPPED", 0)],
                )
                entry = connection.execute(
                    "SELECT t.payee, t.source, s.account_id, s.amount FROM txn t "
                    "JOIN split s ON s.txn_id = t.id ORDER BY s.position"
                ).fetchall()
                self.assertEqual(
                    entry,
                    [
                        ("Landlord updated", "RECURRING", cash.id, -12000),
                        ("Landlord updated", "RECURRING", housing.id, 12000),
                    ],
                )
                self.assertEqual(database.book_check(), [])
            finally:
                database.close()


if __name__ == "__main__":
    unittest.main()
