from __future__ import annotations

import calendar
import sqlite3
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from pem.db import Database
from pem.recurring import RecurringRuleInput, RecurringService, RuleSplit, occurrence_on
from pem.service import LedgerService


class RecurrenceCalendarTests(unittest.TestCase):
    def test_every_anchor_28_to_31_over_48_months_never_drifts(self) -> None:
        for anchor_day in (28, 29, 30, 31):
            anchor = date(2025, 1, anchor_day)
            for k in range(49):
                month_index = k
                year = 2025 + month_index // 12
                month = month_index % 12 + 1
                expected = date(year, month, min(anchor_day, calendar.monthrange(year, month)[1]))
                self.assertEqual(occurrence_on(anchor, "MONTH", 1, k), expected.isoformat())

    def test_month_end_leap_rules_and_year_2100(self) -> None:
        self.assertEqual(occurrence_on(date(2024, 1, 31), "MONTH", 1, 1), "2024-02-29")
        self.assertEqual(occurrence_on(date(2024, 1, 31), "MONTH", 1, 2), "2024-03-31")
        self.assertEqual(occurrence_on(date(2024, 2, 29), "YEAR", 1, 1), "2025-02-28")
        self.assertEqual(occurrence_on(date(2024, 2, 29), "YEAR", 1, 4), "2028-02-29")
        self.assertEqual(occurrence_on(date(2099, 1, 31), "MONTH", 1, 13), "2100-02-28")
        self.assertEqual(occurrence_on(date(2024, 4, 30), "MONTH", 1, 1, month_end=True), "2024-05-31")
        self.assertEqual(occurrence_on(date(2024, 4, 30), "MONTH", 1, 2, month_end=True), "2024-06-30")

    def test_calendar_dates_are_independent_of_time_zone_and_clock_direction(self) -> None:
        instant = datetime(2026, 3, 1, 12, tzinfo=UTC)
        west = instant.astimezone(timezone(timedelta(hours=-11))).date()
        east = instant.astimezone(timezone(timedelta(hours=14))).date()
        self.assertNotEqual(west, east)
        anchor = date(2026, 1, 31)
        self.assertEqual(occurrence_on(anchor, "MONTH", 1, 1), "2026-02-28")
        self.assertEqual(occurrence_on(anchor, "MONTH", 1, 1), "2026-02-28")
        self.assertEqual(occurrence_on(date(2026, 5, 10), "DAY", 3, 2), "2026-05-16")


class RecurringServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.db = Database(self.root / "ledger.db")
        self.db.open()
        connection = self.db.connection()
        connection.execute("PRAGMA synchronous = OFF")
        try:
            self.db.initialise()
            self.ledger = LedgerService(self.db)
            self.cash = self.ledger.add_account("Cash", "ASSET")
            self.housing = self.ledger.add_account("Housing", "EXPENSE")
        finally:
            # Only disposable fixture creation skips fsync; recurrence operations under test use EXTRA.
            connection.execute("PRAGMA synchronous = EXTRA")
        self.service = RecurringService(self.db)
        self.rule_input = RecurringRuleInput(
            name="Rent",
            unit="MONTH",
            every=1,
            anchor="2026-01-31",
            month_end=False,
            until=None,
            payee="Landlord",
            note="home",
            splits=(RuleSplit(self.cash.id, -100_000, "bank"), RuleSplit(self.housing.id, 100_000, "rent")),
        )

    def tearDown(self) -> None:
        self.db.close()
        self.temporary.cleanup()

    def test_catch_up_post_skip_clock_back_delete_and_restart_are_idempotent(self) -> None:
        rule = self.service.add_rule(self.rule_input)
        due = self.service.due(date(2026, 3, 2))
        self.assertEqual([item.due_on for item in due.items], ["2026-01-31", "2026-02-28"])
        skipped = self.service.skip_due([(rule.rule_id, 0)], today=date(2026, 3, 2))
        self.assertIn("Skipped 1", skipped)
        posted = self.service.post_due([(rule.rule_id, 1)], today=date(2026, 3, 2))
        self.assertIn("Posted 1 entry: Rent", posted.message)
        transaction_id = posted.transaction_ids[0]
        self.assertEqual(self.service.due(date(2026, 3, 2)).items, [])
        self.service.post_due([(rule.rule_id, 1)], today=date(2026, 3, 2))
        self.assertEqual(self.transaction_count(), 1)
        register = self.ledger.list_register(self.cash.id)
        self.assertEqual(register[0].origin, "Rent, recurring")
        self.ledger.delete_entry(transaction_id)
        done = (
            self.db.connection()
            .execute("SELECT state, txn_id FROM recurring_done WHERE rule_id = ? AND k = 1", (rule.rule_id,))
            .fetchone()
        )
        self.assertEqual(done, ("POSTED", None))
        self.assertEqual(self.service.due(date(2026, 1, 1)).items, [])
        self.db.close()
        self.db = Database(self.root / "ledger.db")
        self.db.open()
        self.db.initialise()
        self.service = RecurringService(self.db)
        self.ledger = LedgerService(self.db)
        self.service.post_due([(rule.rule_id, 1)], today=date(2026, 3, 2))
        self.assertEqual(self.transaction_count(), 0)
        self.assertEqual(self.db.book_check(), [])

    def test_until_pause_and_due_limit(self) -> None:
        limited = RecurringRuleInput(**{**self.rule_input.__dict__, "until": "2026-02-15"})
        rule = self.service.add_rule(limited)
        self.assertEqual(len(self.service.due(date(2026, 6, 1)).items), 1)
        feedback = self.service.end_rule(rule.rule_id)
        self.assertEqual(feedback, "Ended recurring rule Rent")
        self.assertEqual(self.service.due(date(2026, 6, 1)).items, [])
        many = RecurringRuleInput(
            **{**self.rule_input.__dict__, "name": "Daily", "unit": "DAY", "anchor": "2020-01-01"}
        )
        self.service.add_rule(many)
        page = self.service.due(date(2026, 6, 1))
        self.assertEqual(len(page.items), 500)
        self.assertTrue(page.has_more)
        self.assertGreater(page.total, 500)

    def test_amount_edit_changes_only_unposted_and_schedule_edit_replaces_rule(self) -> None:
        rule = self.service.add_rule(self.rule_input)
        posted = self.service.post_due([(rule.rule_id, 0)], today=date(2026, 2, 1))
        new_splits = (RuleSplit(self.cash.id, -120_000), RuleSplit(self.housing.id, 120_000))
        feedback = self.service.update_amounts(rule.rule_id, "Landlord new", "updated", new_splits)
        self.assertEqual(feedback, "Changed amounts for Rent")
        old_amount = self.ledger.get_entry(posted.transaction_ids[0]).splits[0].amount
        self.assertEqual(old_amount, -100_000)
        changed_input = RecurringRuleInput(
            **{
                **self.rule_input.__dict__,
                "name": "Rent revised",
                "anchor": "2026-03-01",
                "splits": new_splits,
            }
        )
        changed = self.service.change_schedule(rule.rule_id, changed_input)
        old = next(row for row in self.service.list_rules() if row.id == rule.rule_id)
        self.assertTrue(old.ended)
        self.assertNotEqual(changed.rule_id, rule.rule_id)
        self.assertEqual(self.service.due(date(2026, 3, 2)).items[0].k, 0)
        new_post = self.service.post_due([(changed.rule_id, 0)], today=date(2026, 3, 2))
        self.assertEqual(self.ledger.get_entry(new_post.transaction_ids[0]).splits[0].amount, -120_000)
        self.assertEqual(self.transaction_count(), 2)

    def test_invalid_rule_and_unbalanced_splits_are_refused(self) -> None:
        bad = RecurringRuleInput(**{**self.rule_input.__dict__, "every": 100})
        with self.assertRaises(ValueError):
            self.service.add_rule(bad)
        unbalanced = RecurringRuleInput(
            **{**self.rule_input.__dict__, "splits": (RuleSplit(self.cash.id, -1), RuleSplit(self.housing.id, 2))}
        )
        with self.assertRaises(ValueError):
            self.service.add_rule(unbalanced)

    def test_external_lock_and_injected_schedule_failure_roll_back(self) -> None:
        rule = self.service.add_rule(self.rule_input)
        external = sqlite3.connect(self.db.path, isolation_level=None, timeout=0)
        external.execute("BEGIN IMMEDIATE")
        try:
            with self.assertRaises(sqlite3.OperationalError):
                self.service.update_amounts(rule.rule_id, "x", "", self.rule_input.splits)
        finally:
            external.rollback()
            external.close()
        changed = RecurringRuleInput(**{**self.rule_input.__dict__, "name": "Replacement"})
        with patch("pem.recurring.repo.add_recurring_rule", side_effect=OSError("injected")):
            with self.assertRaises(OSError):
                self.service.change_schedule(rule.rule_id, changed)
        self.assertFalse(next(row for row in self.service.list_rules() if row.id == rule.rule_id).ended)
        self.assertEqual(len(self.service.list_rules()), 1)
        self.assertEqual(self.db.book_check(), [])

    def transaction_count(self) -> int:
        return int(self.db.connection().execute("SELECT COUNT(*) FROM txn").fetchone()[0])


if __name__ == "__main__":
    unittest.main()
