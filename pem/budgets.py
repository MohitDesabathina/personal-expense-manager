"""Budget persistence and exact, recomputed rollover semantics."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from pem import repo
from pem.db import Database
from pem.domain import MAX_MINOR_UNITS, format_amount
from pem.repo import AccountRow

Schedule = dict[str, tuple[int | None, str | None]]


@dataclass(frozen=True)
class RolloverResult:
    month: str
    carry: int
    available: int
    next_carry: int


@dataclass(frozen=True)
class BudgetView:
    category_id: int
    category_name: str
    month: str
    amount: int | None
    rollover: str | None
    spent: int
    carry: int | None
    available: int | None
    next_carry: int | None
    budgeted: bool


def valid_month(value: str) -> str:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
        raise ValueError("Month must be YYYY-MM")
    parsed = date.fromisoformat(value + "-01")
    if parsed.strftime("%Y-%m") != value:
        raise ValueError("Month must be YYYY-MM")
    return value


def next_month(month: str) -> str:
    year, month_number = map(int, valid_month(month).split("-"))
    year, zero_month = divmod(year * 12 + month_number, 12)
    return f"{year}-{zero_month + 1:02d}"


def months_between(first: str, last: str) -> list[str]:
    months = []
    current = valid_month(first)
    last = valid_month(last)
    while current <= last:
        months.append(current)
        current = next_month(current)
    return months


def rollover(schedule: Schedule, spends: dict[str, int], target: str) -> RolloverResult | None:
    target = valid_month(target)
    applicable = {month: value for month, value in schedule.items() if month <= target}
    if not applicable:
        return None
    first = min(applicable)
    carry = 0
    active = False
    result: RolloverResult | None = None
    for month in months_between(first, target):
        if month in applicable:
            amount, mode = applicable[month]
            active = amount is not None
            if not active:
                carry = 0
        if not active:
            result = None
            continue
        amount, mode = applicable.get(month, (amount, mode))
        if amount is None or mode is None:
            result = None
            carry = 0
            active = False
            continue
        spent = spends.get(month, 0)
        available = carry + amount - spent
        next_carry = 0 if mode == "NONE" else max(0, available) if mode == "SURPLUS" else available
        result = RolloverResult(month, carry, available, next_carry)
        carry = next_carry
    return result


def month_words(month: str) -> str:
    parsed = date.fromisoformat(valid_month(month) + "-01")
    return f"{parsed.strftime('%B')} {parsed.year}"


class BudgetService:
    def __init__(self, database: Database) -> None:
        self.database = database

    def set_budget(self, category_id: int, month: str, amount: int | None, mode: str | None, scope: str) -> str:
        month = valid_month(month)
        if scope not in ("THIS_MONTH", "FROM_NOW"):
            raise ValueError("Choose this month only or from this month on")
        if amount is None or mode is None:
            if amount is not None or mode is not None or scope != "FROM_NOW":
                raise ValueError("Budget amount and rollover must both be set, or both be NULL")
        elif not 0 <= amount <= MAX_MINOR_UNITS or mode not in ("NONE", "SURPLUS", "ALL"):
            raise ValueError("Choose a non-negative amount and a rollover mode")
        with self.database.tx() as connection:
            category = repo.find_account(connection, category_id)
            if category is None or category.kind != "EXPENSE" or category.archived:
                raise ValueError("Choose an active expense category")
            previous = repo.effective_budget(connection, category_id, month)
            repo.upsert_budget(connection, category_id, month, amount, mode)
            if scope == "THIS_MONTH":
                following = next_month(month)
                if previous is not None and previous.amount is not None:
                    repo.upsert_budget(connection, category_id, following, previous.amount, previous.rollover)
                else:
                    repo.upsert_budget(connection, category_id, following, None, None)
        category_name = category.name
        if amount is None:
            return f"{category_name}: no budget from {month_words(month)}"
        mode_words = {"NONE": "no carry", "SURPLUS": "leftover carries over", "ALL": "all remaining carries over"}
        when = f"for {month_words(month)} only" if scope == "THIS_MONTH" else f"from {month_words(month)}"
        assert mode is not None
        decimals = int(self.database.connection().execute("SELECT decimals FROM book WHERE id = 1").fetchone()[0])
        return f"{category_name}: {format_amount(amount, decimals)} {when}, {mode_words[mode]}"

    def budget_for(self, category_id: int, month: str) -> BudgetView:
        month = valid_month(month)
        connection = self.database.connection()
        category = repo.find_account(connection, category_id)
        if category is None:
            raise ValueError("Category no longer exists")
        return self._view(connection, category, month)

    def month_rows(self, month: str) -> list[BudgetView]:
        month = valid_month(month)
        connection = self.database.connection()
        accounts = [account for account in repo.list_accounts(connection) if account.kind == "EXPENSE"]
        all_rows = repo.all_budget_rows(connection, month)
        spending_by_month: dict[tuple[int, str], int] = {}
        first = f"{min(row.from_month for row in all_rows)}-01" if all_rows else f"{month}-01"
        spending_by_month = {
            (category_id, current): amount
            for category_id, current, amount in repo.category_spending_range(connection, first, f"{month}-31")
        }
        budgets: dict[int, list[repo.BudgetRow]] = {}
        for row in all_rows:
            budgets.setdefault(row.category_id, []).append(row)
        views = []
        for account in accounts:
            rows = budgets.get(account.id, [])
            schedule = {row.from_month: (row.amount, row.rollover) for row in rows}
            spends = {
                current: spending_by_month.get((account.id, current), 0)
                for current in months_between(min(schedule), month)
            } if rows else {}
            result = rollover(schedule, spends, month)
            views.append(self._build_view(account, month, rows, result, spending_by_month.get((account.id, month), 0)))
        return views

    def _view(self, connection: object, category: AccountRow, month: str) -> BudgetView:
        rows = repo.budget_rows(connection, category.id, month)  # type: ignore[arg-type]
        schedule = {row.from_month: (row.amount, row.rollover) for row in rows}
        spends: dict[str, int] = {}
        if rows:
            for current in months_between(min(schedule), month):
                spends[current] = repo.category_spending(connection, category.id, current)  # type: ignore[arg-type]
        result = rollover(schedule, spends, month)
        spent = repo.category_spending(connection, category.id, month)  # type: ignore[arg-type]
        return self._build_view(category, month, rows, result, spent)

    @staticmethod
    def _build_view(
        category: AccountRow,
        month: str,
        rows: list[repo.BudgetRow],
        result: RolloverResult | None,
        spent: int,
    ) -> BudgetView:
        effective = rows[-1] if rows else None
        if result is None or effective is None or effective.amount is None:
            return BudgetView(category.id, category.name, month, None, None, spent, None, None, None, False)
        return BudgetView(
            category.id,
            category.name,
            month,
            effective.amount,
            effective.rollover,
            spent,
            result.carry,
            result.available,
            result.next_carry,
            True,
        )


__all__ = [
    "BudgetService",
    "BudgetView",
    "RolloverResult",
    "month_words",
    "months_between",
    "next_month",
    "rollover",
    "valid_month",
]
