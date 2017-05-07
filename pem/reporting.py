# ruff: noqa: E501 -- the escaped HTML template keeps whole tags on separate lines.
"""Signed monthly reporting, chart payloads, and escaped atomic HTML export."""

from __future__ import annotations

import base64
import calendar
import html
import os
import time
from dataclasses import dataclass
from pathlib import Path

from pem import repo
from pem.budgets import Schedule, month_words, months_between, rollover, valid_month
from pem.charts import income_spending_history_chart, spending_by_category_chart
from pem.db import Database
from pem.domain import format_amount

OWN_KINDS = {"ASSET", "LIABILITY"}


@dataclass(frozen=True)
class ReportAccount:
    account_id: int
    name: str
    kind: str
    start: int
    end: int
    archived: bool
    system: bool


@dataclass(frozen=True)
class ReportCategory:
    category_id: int
    name: str
    spent: int
    budget: int | None
    carry: int | None
    available: int | None
    archived: bool
    system: bool


@dataclass(frozen=True)
class MonthAggregate:
    month: str
    income: int
    spending: int


@dataclass(frozen=True)
class ReportTimings:
    query_ms: int
    budget_ms: int
    chart_ms: int
    total_ms: int
    query_count: int


@dataclass(frozen=True)
class MonthlyReport:
    month: str
    first: str
    last: str
    currency: str
    decimals: int
    own_start: int
    own_end: int
    income: int
    spending: int
    equity_flow: int
    net: int
    identity_difference: int
    accounts: list[ReportAccount]
    categories: list[ReportCategory]
    history: list[MonthAggregate]
    spending_chart: bytes
    history_chart: bytes
    timings: ReportTimings


def month_bounds(month: str) -> tuple[str, str]:
    month = valid_month(month)
    year, month_number = map(int, month.split("-"))
    last_day = calendar.monthrange(year, month_number)[1]
    return f"{month}-01", f"{month}-{last_day:02d}"


def previous_month(month: str) -> str:
    year, month_number = map(int, valid_month(month).split("-"))
    year, zero_month = divmod(year * 12 + month_number - 2, 12)
    return f"{year}-{zero_month + 1:02d}"


def months_ago(month: str, count: int) -> str:
    result = valid_month(month)
    for _ in range(count):
        result = previous_month(result)
    return result


class ReportService:
    def __init__(self, database: Database) -> None:
        self.database = database

    def monthly_report(self, month: str, include_charts: bool = True) -> MonthlyReport:
        started = time.perf_counter()
        month = valid_month(month)
        first, last = month_bounds(month)
        connection = self.database.connection()
        query_started = time.perf_counter()
        currency, decimals = repo.book_metadata(connection)
        account_sums = repo.report_account_sums(connection, first, last)
        history_first = months_ago(month, 11)
        history_sums = repo.report_history_sums(connection, f"{history_first}-01", last)
        budget_rows = repo.all_budget_rows(connection, month)
        spending_by_month: dict[tuple[int, str], int] = {}
        if budget_rows:
            earliest = min(row.from_month for row in budget_rows)
            spending_by_month = {
                (category_id, current): amount
                for category_id, current, amount in repo.category_spending_range(connection, f"{earliest}-01", last)
            }
        query_ms = int((time.perf_counter() - query_started) * 1000)

        accounts = [
            ReportAccount(account.id, account.name, account.kind, start, end, account.archived, account.system)
            for account, start, end, _current in account_sums
            if account.kind in OWN_KINDS
        ]
        own_start = sum(row.start for row in accounts)
        own_end = sum(row.end for row in accounts)
        income = -sum(current for account, _start, _end, current in account_sums if account.kind == "INCOME")
        spending = sum(current for account, _start, _end, current in account_sums if account.kind == "EXPENSE")
        equity_flow = -sum(current for account, _start, _end, current in account_sums if account.kind == "EQUITY")

        budget_started = time.perf_counter()
        budgets: dict[int, list[repo.BudgetRow]] = {}
        for row in budget_rows:
            budgets.setdefault(row.category_id, []).append(row)
        categories: list[ReportCategory] = []
        for account, _start, _end, current in account_sums:
            if account.kind != "EXPENSE":
                continue
            rows = budgets.get(account.id, [])
            result = None
            effective = rows[-1] if rows else None
            if rows:
                schedule: Schedule = {row.from_month: (row.amount, row.rollover) for row in rows}
                spends = {
                    current_month: spending_by_month.get((account.id, current_month), 0)
                    for current_month in months_between(min(schedule), month)
                }
                result = rollover(schedule, spends, month)
            budgeted = result is not None and effective is not None and effective.amount is not None
            categories.append(
                ReportCategory(
                    account.id,
                    account.name,
                    current,
                    effective.amount if budgeted and effective is not None else None,
                    result.carry if budgeted and result is not None else None,
                    result.available if budgeted and result is not None else None,
                    account.archived,
                    account.system,
                )
            )
        budget_ms = int((time.perf_counter() - budget_started) * 1000)

        history_by_month = {current: (income_value, spent) for current, income_value, spent in history_sums}
        history = [
            MonthAggregate(current, *history_by_month.get(current, (0, 0)))
            for current in months_between(history_first, month)
        ]
        chart_started = time.perf_counter()
        spending_chart = (
            spending_by_category_chart([(row.name, row.spent) for row in categories]) if include_charts else b""
        )
        history_chart = (
            income_spending_history_chart([(row.month, row.income, row.spending) for row in history])
            if include_charts
            else b""
        )
        chart_ms = int((time.perf_counter() - chart_started) * 1000)
        net = income - spending + equity_flow
        own_change = own_end - own_start
        timings = ReportTimings(
            query_ms, budget_ms, chart_ms, int((time.perf_counter() - started) * 1000), 5 if budget_rows else 4
        )
        return MonthlyReport(
            month,
            first,
            last,
            currency,
            decimals,
            own_start,
            own_end,
            income,
            spending,
            equity_flow,
            net,
            own_change - net,
            accounts,
            categories,
            history,
            spending_chart,
            history_chart,
            timings,
        )


def report_html(report: MonthlyReport) -> str:
    escape = html.escape

    def money(value: int | None) -> str:
        if value is None:
            return "—"
        return f"{escape(report.currency)} {escape(format_amount(value, report.decimals))}"

    category_rows = "".join(
        "<tr>"
        f"<td>{escape(row.name)}{' (archived)' if row.archived else ''}</td>"
        f"<td>{money(row.spent)}</td><td>{money(row.budget)}</td>"
        f"<td>{money(row.carry)}</td><td>{money(row.available)}</td>"
        "</tr>"
        for row in report.categories
    )
    account_rows = "".join(
        "<tr>"
        f"<td>{escape(row.name)}{' (archived)' if row.archived else ''}{' (system)' if row.system else ''}</td>"
        f"<td>{escape(row.kind)}</td><td>{money(row.start)}</td><td>{money(row.end)}</td>"
        "</tr>"
        for row in report.accounts
    )
    history_rows = "".join(
        f"<tr><td>{escape(row.month)}</td><td>{money(row.income)}</td><td>{money(row.spending)}</td></tr>"
        for row in report.history
    )
    title = f"Monthly report — {month_words(report.month)}"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#20242a}}
table{{border-collapse:collapse;width:100%;margin:1rem 0 2rem}}th,td{{border:1px solid #c8cdd3;padding:.45rem;text-align:right}}
th:first-child,td:first-child{{text-align:left}}th{{background:#eef1f4}}img{{max-width:100%;height:auto}}.warning{{padding:.7rem;background:#fff3cd}}</style>
</head><body><h1>{escape(title)}</h1>
<p class="warning"><strong>This HTML report is not encrypted.</strong> Account and category names and amounts are readable by anyone who can open it.</p>
<p>Period: {escape(report.first)} through {escape(report.last)} (inclusive). All amounts are signed integer minor units in {escape(report.currency)}.</p>
<table><caption>Income, spending and exact ownership reconciliation</caption>
<tr><th>Income</th><th>Spending</th><th>Equity flow</th><th>Net</th><th>Own(start)</th><th>Own(end)</th><th>Identity difference</th></tr>
<tr><td>{money(report.income)}</td><td>{money(report.spending)}</td><td>{money(report.equity_flow)}</td><td>{money(report.net)}</td><td>{money(report.own_start)}</td><td>{money(report.own_end)}</td><td>{money(report.identity_difference)}</td></tr></table>
<p><code>Own(end) - Own(start) = income - spending + equity_flow</code>. Pre-period openings affect only Own(start); transfers between own accounts cancel.</p>
<h2>Spending by category</h2><table><tr><th>Category</th><th>Spent (refunds reduce)</th><th>Budget</th><th>Carry in</th><th>Available</th></tr>{category_rows}</table>
<img alt="Spending by category chart" src="data:image/png;base64,{base64.b64encode(report.spending_chart).decode("ascii")}">
<h2>Own account balances</h2><table><tr><th>Account</th><th>Type</th><th>Start</th><th>End</th></tr>{account_rows}</table>
<h2>Twelve-month history</h2><table><tr><th>Month</th><th>Income</th><th>Spending</th></tr>{history_rows}</table>
<img alt="Twelve months of income and spending" src="data:image/png;base64,{base64.b64encode(report.history_chart).decode("ascii")}">
</body></html>"""


class ReportIOError(OSError):
    """A safe report-write failure that never exposes an OS path or error string."""


def write_report(path: Path, report: MonthlyReport) -> str:
    part = path.with_name(path.name + ".part")
    try:
        with part.open("w", encoding="utf-8", newline="\n") as stream:
            stream.write(report_html(report))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(part, path)
    except OSError as error:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        raise ReportIOError("Report could not be written; the previous report was kept") from error
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return f"Saved report for {month_words(report.month)}"


__all__ = [
    "MonthAggregate",
    "MonthlyReport",
    "ReportAccount",
    "ReportCategory",
    "ReportService",
    "ReportTimings",
    "month_bounds",
    "months_ago",
    "previous_month",
    "report_html",
    "write_report",
]
