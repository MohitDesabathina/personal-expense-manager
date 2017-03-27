"""Anchored recurring dates, durable occurrence decisions, and transactional posting."""

from __future__ import annotations

import calendar
import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from pem import repo
from pem.db import Database
from pem.domain import MAX_MINOR_UNITS, display_name, name_key, valid_date
from pem.repo import RecurringRuleRow, SplitRow


@dataclass(frozen=True)
class RuleSplit:
    account_id: int
    amount: int
    memo: str = ""


@dataclass(frozen=True)
class RecurringRuleInput:
    name: str
    unit: str
    every: int
    anchor: str
    month_end: bool
    until: str | None
    payee: str
    note: str
    splits: tuple[RuleSplit, ...]


@dataclass(frozen=True)
class RuleReceipt:
    rule_id: int
    message: str


@dataclass(frozen=True)
class DueOccurrence:
    rule_id: int
    k: int
    due_on: str
    name: str
    payee: str
    amount: int


@dataclass(frozen=True)
class DuePage:
    items: list[DueOccurrence]
    total: int
    has_more: bool


@dataclass(frozen=True)
class PostReceipt:
    message: str
    transaction_ids: tuple[int, ...]


def occurrence_on(anchor: date, unit: str, every: int, k: int, month_end: bool = False) -> str:
    if unit not in ("DAY", "WEEK", "MONTH", "YEAR") or not 1 <= every <= 99 or k < 0:
        raise ValueError("Invalid recurring schedule")
    if unit == "DAY":
        result = anchor + timedelta(days=every * k)
    elif unit == "WEEK":
        result = anchor + timedelta(weeks=every * k)
    elif unit == "MONTH":
        month_index = anchor.year * 12 + anchor.month - 1 + every * k
        year, zero_month = divmod(month_index, 12)
        month = zero_month + 1
        day = calendar.monthrange(year, month)[1] if month_end else min(anchor.day, calendar.monthrange(year, month)[1])
        result = date(year, month, day)
    else:
        year = anchor.year + every * k
        day = min(anchor.day, calendar.monthrange(year, anchor.month)[1])
        result = date(year, anchor.month, day)
    return result.isoformat()


def local_today() -> date:
    return date.today()


class RecurringService:
    def __init__(self, database: Database) -> None:
        self.database = database

    def add_rule(self, rule: RecurringRuleInput) -> RuleReceipt:
        with self.database.tx() as connection:
            rule_id = self._insert_rule(connection, rule)
        return RuleReceipt(rule_id, f"Added recurring rule {display_name(rule.name)}")

    def _insert_rule(self, connection: sqlite3.Connection, rule: RecurringRuleInput) -> int:
        cleaned = self._validate_rule(connection, rule)
        key = name_key(cleaned.name)
        if any(existing.name_key == key for existing in repo.list_recurring_rules(connection)):  # type: ignore[arg-type]
            raise ValueError(f"Recurring rule name in use: {cleaned.name}")
        rule_id = repo.add_recurring_rule(  # type: ignore[arg-type]
            connection,
            cleaned.name,
            key,
            cleaned.unit,
            cleaned.every,
            cleaned.anchor,
            cleaned.month_end,
            cleaned.until,
            cleaned.payee,
            cleaned.note,
        )
        repo.update_recurring_amounts(  # type: ignore[arg-type]
            connection,
            rule_id,
            cleaned.payee,
            cleaned.note,
            [SplitRow(split.account_id, split.amount, split.memo) for split in cleaned.splits],
        )
        return rule_id

    def update_amounts(self, rule_id: int, payee: str, note: str, splits: tuple[RuleSplit, ...]) -> str:
        with self.database.tx() as connection:
            rule = self._rule(connection, rule_id)
            if rule.ended:
                raise ValueError("This recurring rule has ended")
            cleaned_payee = display_name(payee)
            self._validate_splits(connection, splits)
            repo.update_recurring_amounts(
                connection,
                rule_id,
                cleaned_payee,
                note,
                [SplitRow(split.account_id, split.amount, split.memo) for split in splits],
            )
        return f"Changed amounts for {rule.name}"

    def change_schedule(self, rule_id: int, replacement: RecurringRuleInput) -> RuleReceipt:
        with self.database.tx() as connection:
            old = self._rule(connection, rule_id)
            if old.ended:
                raise ValueError("This recurring rule has already ended")
            repo.set_recurring_ended(connection, rule_id)
            new_id = self._insert_rule(connection, replacement)
        return RuleReceipt(new_id, f"Changed schedule {old.name}; started {replacement.name}")

    def end_rule(self, rule_id: int) -> str:
        with self.database.tx() as connection:
            rule = self._rule(connection, rule_id)
            if not rule.ended:
                repo.set_recurring_ended(connection, rule_id)
        return f"Ended recurring rule {rule.name}"

    def list_rules(self) -> list[RecurringRuleRow]:
        return repo.list_recurring_rules(self.database.connection())

    def rule_details(self, rule_id: int) -> RecurringRuleInput:
        connection = self.database.connection()
        rule = self._rule(connection, rule_id)
        splits = repo.recurring_splits(connection, rule_id)
        return RecurringRuleInput(
            rule.name,
            rule.unit,
            rule.every,
            rule.anchor,
            rule.month_end,
            rule.until,
            rule.payee,
            rule.note,
            tuple(RuleSplit(split.account_id, split.amount, split.memo) for split in splits),
        )

    def due(self, today: date | None = None, limit: int = 500) -> DuePage:
        today = today or local_today()
        if limit != 500:
            raise ValueError("Due pages contain at most 500 occurrences")
        connection = self.database.connection()
        occurrences: list[DueOccurrence] = []
        for rule in repo.list_recurring_rules(connection, active_only=True):
            done = repo.recurring_done_keys(connection, rule.id)
            splits = repo.recurring_splits(connection, rule.id)
            anchor = valid_date(rule.anchor)
            until = valid_date(rule.until) if rule.until is not None else None
            k = 0
            while True:
                due_on = occurrence_on(anchor, rule.unit, rule.every, k, rule.month_end)
                parsed = valid_date(due_on)
                if parsed > today or (until is not None and parsed > until):
                    break
                if k not in done:
                    occurrences.append(DueOccurrence(rule.id, k, due_on, rule.name, rule.payee, abs(splits[0].amount)))
                k += 1
        occurrences.sort(key=lambda item: (item.due_on, item.rule_id, item.k))
        return DuePage(occurrences[:limit], len(occurrences), len(occurrences) > limit)

    def post_due(self, items: list[tuple[int, int]], today: date | None = None) -> PostReceipt:
        today = today or local_today()
        transaction_ids: list[int] = []
        names: list[str] = []
        with self.database.tx() as connection:
            for rule_id, k in items:
                rule, due_on = self._due_for_write(connection, rule_id, k, today)
                if repo.recurring_done_exists(connection, rule_id, k):
                    continue
                splits = repo.recurring_splits(connection, rule_id)
                transaction_id = repo.add_entry(connection, due_on, rule.payee, rule.note, splits, source="RECURRING")
                repo.add_recurring_done(connection, rule_id, k, due_on, "POSTED", transaction_id)
                transaction_ids.append(transaction_id)
                if rule.name not in names:
                    names.append(rule.name)
        message = f"Posted {len(transaction_ids)} {'entry' if len(transaction_ids) == 1 else 'entries'}"
        if names:
            message += ": " + ", ".join(names)
        return PostReceipt(message, tuple(transaction_ids))

    def skip_due(self, items: list[tuple[int, int]], today: date | None = None) -> str:
        today = today or local_today()
        skipped = 0
        names: list[str] = []
        with self.database.tx() as connection:
            for rule_id, k in items:
                rule, due_on = self._due_for_write(connection, rule_id, k, today)
                if repo.recurring_done_exists(connection, rule_id, k):
                    continue
                repo.add_recurring_done(connection, rule_id, k, due_on, "SKIPPED", None)
                skipped += 1
                if rule.name not in names:
                    names.append(rule.name)
        message = f"Skipped {skipped} recurring {'entry' if skipped == 1 else 'entries'}"
        if names:
            message += ": " + ", ".join(names)
        return message

    def _due_for_write(
        self, connection: sqlite3.Connection, rule_id: int, k: int, today: date
    ) -> tuple[RecurringRuleRow, str]:
        rule = self._rule(connection, rule_id)
        if rule.ended:
            raise ValueError("This recurring rule has ended")
        due_on = occurrence_on(valid_date(rule.anchor), rule.unit, rule.every, k, rule.month_end)
        if valid_date(due_on) > today or (rule.until is not None and due_on > rule.until):
            raise ValueError("This occurrence is not due")
        return rule, due_on

    @staticmethod
    def _rule(connection: sqlite3.Connection, rule_id: int) -> RecurringRuleRow:
        rule = repo.find_recurring_rule(connection, rule_id)  # type: ignore[arg-type]
        if rule is None:
            raise ValueError("Recurring rule no longer exists")
        return rule

    def _validate_rule(self, connection: sqlite3.Connection, rule: RecurringRuleInput) -> RecurringRuleInput:
        name = display_name(rule.name)
        payee = display_name(rule.payee)
        anchor = valid_date(rule.anchor).isoformat()
        until = valid_date(rule.until).isoformat() if rule.until is not None else None
        if rule.unit not in ("DAY", "WEEK", "MONTH", "YEAR") or not 1 <= rule.every <= 99:
            raise ValueError("Choose a recurring unit and an interval from 1 to 99")
        if rule.month_end and rule.unit != "MONTH":
            raise ValueError("Last day of the month applies to monthly rules")
        if until is not None and until < anchor:
            raise ValueError("The final occurrence cannot be before the anchor")
        self._validate_splits(connection, rule.splits)
        return RecurringRuleInput(
            name, rule.unit, rule.every, anchor, rule.month_end, until, payee, rule.note, rule.splits
        )

    @staticmethod
    def _validate_splits(connection: sqlite3.Connection, splits: tuple[RuleSplit, ...]) -> None:
        if not 2 <= len(splits) <= 100 or any(
            split.amount == 0 or abs(split.amount) > MAX_MINOR_UNITS for split in splits
        ):
            raise ValueError("Recurring entries need 2 to 100 non-zero splits")
        if sum(split.amount for split in splits) != 0:
            raise ValueError("Recurring splits must add up to zero")
        for split in splits:
            account = repo.find_account(connection, split.account_id)  # type: ignore[arg-type]
            if account is None or account.archived:
                raise ValueError("Choose an active account for every recurring split")


__all__ = [
    "DueOccurrence",
    "DuePage",
    "PostReceipt",
    "RecurringRuleInput",
    "RecurringRuleRow",
    "RecurringService",
    "RuleReceipt",
    "RuleSplit",
    "local_today",
    "occurrence_on",
]
