from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path

from pem.budgets import BudgetService
from pem.db import Database
from pem.importing import CsvProfile, ImportService
from pem.recurring import RecurringRuleInput, RecurringService, RuleSplit
from pem.reporting import ReportService
from pem.service import LedgerService


class ApprovedRowIdentityTests(unittest.TestCase):
    def test_identical_purchases_are_distinguishable_across_every_approved_list(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            database = Database(root / "ledger.db")
            database.open()
            try:
                database.initialise("USD")
                ledger = LedgerService(database)
                cash = ledger.add_account("Everyday Cash", "ASSET")
                food = ledger.add_account("Coffee and food", "EXPENSE")
                first = ledger.add_two_split_entry(
                    "2026-05-03", "Corner Coffee", "Same genuine purchase", cash.id, food.id, 475
                )
                second = ledger.add_two_split_entry(
                    "2026-05-03", "Corner Coffee", "Same genuine purchase", cash.id, food.id, 475
                )
                self.assertNotEqual(first.transaction_id, second.transaction_id)
                self.assertIn(f"#{first.transaction_id}", first.message)
                self.assertIn(f"#{second.transaction_id}", second.message)
                self.assertNotEqual(first.message, second.message)

                register = ledger.register_page(cash.id).rows
                identical = [row for row in register if row.payee == "Corner Coffee"]
                self.assertEqual(len(identical), 2)
                self.assertEqual(
                    {row.transaction_id for row in identical}, {first.transaction_id, second.transaction_id}
                )
                for row in identical:
                    self.assertEqual(
                        (row.on_date, row.category, row.amount, row.origin),
                        ("2026-05-03", food.name, -475, "typed"),
                    )
                deleted = ledger.delete_entry(first.transaction_id)
                self.assertIn(f"#{first.transaction_id}", deleted.message)
                self.assertIn("Corner Coffee", deleted.message)

                statement = root / "identical.csv"
                statement.write_text(
                    "2026-05-04,-4.75,Corner Coffee\n2026-05-04,-4.75,Corner Coffee\n", encoding="utf-8"
                )
                imports = ImportService(database)
                preview = imports.preview_file(statement, cash.id, CsvProfile())
                self.assertEqual([row.line for row in preview.rows], [1, 2])
                self.assertEqual([row.bank_text for row in preview.rows], ["Corner Coffee", "Corner Coffee"])
                self.assertNotEqual(preview.rows[0].key, preview.rows[1].key)
                self.assertTrue(all(row.display_date == "4 May 2026" for row in preview.rows))

                budget = BudgetService(database).month_rows("2026-05")
                coffee_budget = next(row for row in budget if row.category_id == food.id)
                self.assertEqual((coffee_budget.category_name, coffee_budget.month), (food.name, "2026-05"))

                recurring = RecurringService(database)
                rule = recurring.add_rule(
                    RecurringRuleInput(
                        "Weekly coffee",
                        "WEEK",
                        1,
                        "2026-05-03",
                        False,
                        None,
                        "Corner Coffee",
                        "Recurring purchase",
                        (RuleSplit(cash.id, -475), RuleSplit(food.id, 475)),
                    )
                )
                named_rule = next(row for row in recurring.list_rules() if row.id == rule.rule_id)
                self.assertEqual(named_rule.name, "Weekly coffee")
                due = next(item for item in recurring.due(date(2026, 5, 3)).items if item.rule_id == rule.rule_id)
                self.assertEqual((due.name, due.due_on), ("Weekly coffee", "2026-05-03"))

                report = ReportService(database).monthly_report("2026-05", include_charts=False)
                self.assertEqual(report.month, "2026-05")
                self.assertIn(food.name, {row.name for row in report.categories})
                self.assertIn(cash.name, {row.name for row in report.accounts})
                self.assertEqual(
                    {account.name for account in ledger.list_accounts()},
                    {account.name for account in ledger.list_account_choices()},
                )
                self.assertEqual(database.book_check(), [])
            finally:
                database.close()


if __name__ == "__main__":
    unittest.main()
