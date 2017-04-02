"""Deterministic, richly populated synthetic sample data; no external inputs."""

from __future__ import annotations

import csv
import random
from datetime import date
from pathlib import Path

from pem.budgets import BudgetService
from pem.db import Database
from pem.recurring import RecurringRuleInput, RecurringService, RuleSplit
from pem.service import LedgerService

SEED = 20170102
CATEGORY_NAMES = (
    "Groceries",
    "Dining out",
    "Rent",
    "Utilities",
    "Internet",
    "Transport",
    "Fuel",
    "Healthcare",
    "Pharmacy",
    "Insurance",
    "Gym",
    "Entertainment",
    "Books",
    "Clothing",
    "Home supplies",
    "Gifts",
    "Travel",
    "Education",
)
MERCHANTS = (
    "Corner Market",
    "Northside Books",
    "City Transit",
    "Blue Bicycle Cafe",
    "Green Grocer",
    "Neighbourhood Pharmacy",
    "Stationery House",
    "Riverside Cinema",
)


def month_start(value: date) -> date:
    return value.replace(day=1)


def previous_month(value: date) -> date:
    first = month_start(value)
    previous = first.toordinal() - 1
    return date.fromordinal(previous).replace(day=1)


def sample_months(today: date) -> list[date]:
    months = [month_start(today)]
    for _ in range(11):
        months.append(previous_month(months[-1]))
    return list(reversed(months))


def _statement_rows(today: date) -> list[tuple[str, str, str, str]]:
    month = today.strftime("%Y-%m")
    return [
        (f"{month}-02", "-42.75", "Corner Market", "DEMO-CLEAN-001"),
        (f"{month}-04", "-8.50", "Blue Bicycle Cafe", "DEMO-CLEAN-002"),
        (f"{month}-06", "-21.30", "City Transit", "DEMO-CLEAN-003"),
        (f"{month}-09", "-16.20", "Northside Books", "DEMO-CLEAN-004"),
        (f"{month}-12", "-31.40", "Green Grocer", "DEMO-CLEAN-005"),
        (f"{month}-15", "-12.00", "Riverside Cinema", "DEMO-CLEAN-006"),
    ]


def write_sample_statements(data_dir: Path, today: date) -> tuple[Path, Path, Path]:
    statement_dir = data_dir / "sample-statements"
    statement_dir.mkdir(parents=True, exist_ok=True)
    clean = statement_dir / "sample-clean.csv"
    overlapping = statement_dir / "sample-overlapping.csv"
    with_errors = statement_dir / "sample-with-errors.csv"
    rows = _statement_rows(today)
    overlap_rows = [
        *rows[:3],
        (f"{today:%Y-%m}-18", "-24.60", "Corner Market", "DEMO-OVERLAP-004"),
        (f"{today:%Y-%m}-20", "-7.80", "Blue Bicycle Cafe", "DEMO-OVERLAP-005"),
        (f"{today:%Y-%m}-22", "-18.90", "Stationery House", "DEMO-OVERLAP-006"),
    ]
    error_rows = [
        rows[0],
        (f"{today:%Y-%m}-31", "-10.00", "Invalid calendar date", "DEMO-ERROR-002"),
        (f"{today:%Y-%m}-08", "-10.999", "Too many decimal places", "DEMO-ERROR-003"),
        (f"{today:%Y-%m}-10", "-11.25", "Valid row after errors", "DEMO-ERROR-004"),
    ]
    for path, contents in ((clean, rows), (overlapping, overlap_rows), (with_errors, error_rows)):
        with path.open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream, lineterminator="\n").writerows(contents)
    return clean, overlapping, with_errors


def create_sample(path: Path, *, today: date | None = None) -> None:
    """Create the synthetic USD sample and reusable statements, preserving an existing sample."""

    setup_date = today or date.today()
    path.parent.mkdir(parents=True, exist_ok=True)
    write_sample_statements(path.parent, setup_date)
    database = Database(path)
    try:
        database.open()
        database.initialise("USD")
        ledger = LedgerService(database)
        if any(account.name == "Demo Everyday Checking" for account in ledger.list_accounts()):
            return

        # Only disposable synthetic data uses non-fsynced setup commits.
        # The setting is restored before the book check, and personal ledgers always use EXTRA.
        database.connection().execute("PRAGMA synchronous = OFF")
        checking = ledger.add_account("Demo Everyday Checking", "ASSET")
        savings = ledger.add_account("Demo Savings", "ASSET")
        cash = ledger.add_account("Demo Cash Wallet", "ASSET")
        credit = ledger.add_account("Demo Credit Card", "LIABILITY")
        own = (checking, savings, cash, credit)
        categories = [ledger.add_account(name, "EXPENSE") for name in CATEGORY_NAMES]
        category = {account.name: account for account in categories}
        income = ledger.add_account("Demo Salary", "INCOME")
        equity = next(account for account in ledger.list_accounts() if account.kind == "EQUITY")
        months = sample_months(setup_date)
        first_month = months[0].strftime("%Y-%m")

        for index, account in enumerate(own):
            ledger.add_two_split_entry(
                first_month + "-01",
                "Opening balance",
                "Synthetic demo opening balance",
                equity.id,
                account.id,
                (250000, 100000, 15000, 0)[index] or 100,
            )
        if credit.id:
            ledger.add_two_split_entry(
                first_month + "-01",
                "Opening credit card balance",
                "Synthetic demo liability",
                credit.id,
                equity.id,
                12500,
            )

        rng = random.Random(SEED)
        for month in months:
            month_text = month.strftime("%Y-%m")
            ledger.add_two_split_entry(
                month_text + "-01", "Demo Employer", "Synthetic monthly salary", income.id, checking.id, 425000
            )
            for purchase in range(10):
                day = 2 + purchase * 2
                on_date = date(month.year, month.month, day)
                if on_date > setup_date:
                    continue
                merchant = MERCHANTS[rng.randrange(len(MERCHANTS))]
                target = categories[(purchase + rng.randrange(len(categories))) % len(categories)]
                source = credit if purchase % 4 == 3 else checking if purchase % 3 else cash
                amount = rng.randrange(650, 14500)
                ledger.add_two_split_entry(
                    on_date.isoformat(), merchant, "Synthetic demo purchase", source.id, target.id, amount
                )

        for _ in range(2):
            ledger.add_two_split_entry(
                setup_date.isoformat(),
                "Blue Bicycle Cafe",
                "Two genuine identical purchases",
                checking.id,
                category["Dining out"].id,
                875,
            )

        budgets = BudgetService(database)
        for index, account in enumerate(categories):
            budgets.set_budget(
                account.id,
                first_month,
                15000 + index * 2500,
                ("NONE", "SURPLUS", "ALL")[index % 3],
                "FROM_NOW",
            )

        recurring = RecurringService(database)
        rule_specs = (
            ("Rent", "Rent", "Landlord", checking, category["Rent"], 1, 145000),
            ("Internet", "Internet", "Fibre Provider", credit, category["Internet"], 5, 4999),
            ("Gym membership", "Gym", "Community Gym", checking, category["Gym"], 10, 3500),
        )
        for name, _label, payee, source, target, day, amount in rule_specs:
            recurring.add_rule(
                RecurringRuleInput(
                    name,
                    "MONTH",
                    1,
                    f"{first_month}-{day:02d}",
                    False,
                    None,
                    payee,
                    "Synthetic demo recurring rule",
                    (RuleSplit(source.id, -amount), RuleSplit(target.id, amount)),
                )
            )
        database.connection().execute("PRAGMA synchronous = EXTRA")
        if database.book_check():
            raise RuntimeError("Synthetic sample failed its book check")
    finally:
        database.close()


__all__ = ["CATEGORY_NAMES", "SEED", "create_sample", "sample_months", "write_sample_statements"]
