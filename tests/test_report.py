from __future__ import annotations

import random
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pem import repo
from pem.budgets import BudgetService
from pem.db import Database
from pem.reporting import ReportService, report_html, write_report
from pem.service import LedgerService


class MemoryDatabase(Database):
    def __init__(self, root: Path) -> None:
        super().__init__(root / "unused.db")
        self._connection = sqlite3.connect(":memory:", isolation_level=None)

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None


class ReportFixture:
    def __init__(self, root: Path, currency: str = "USD", memory: bool = False) -> None:
        self.database = MemoryDatabase(root) if memory else Database(root / "ledger.db")
        if not memory:
            self.database.open()
        self.database.initialise(currency)
        self.ledger = LedgerService(self.database)
        self.cash = self.ledger.add_account("Cash", "ASSET")
        self.card = self.ledger.add_account("Card", "LIABILITY")
        self.income = self.ledger.add_account("Salary", "INCOME")
        self.food = self.ledger.add_account("Groceries", "EXPENSE")
        self.equity = next(account for account in self.ledger.list_accounts() if account.kind == "EQUITY")

    def add(self, on_date: str, splits: list[tuple[int, int]], source: str = "TYPED") -> None:
        with self.database.tx() as connection:
            repo.add_entry(
                connection,
                on_date,
                "Fixture",
                "",
                [repo.SplitRow(account_id, amount, "") for account_id, amount in splits],
                source=source,
            )

    def close(self) -> None:
        self.database.close()


class MonthlyIdentityTests(unittest.TestCase):
    def test_two_hundred_seeded_ledgers_match_exact_signed_identity(self) -> None:
        currencies = ("USD", "JPY", "KWD")
        for seed in range(200):
            with self.subTest(seed=seed), tempfile.TemporaryDirectory() as temporary:
                rng = random.Random(20170102 + seed)
                fixture = ReportFixture(Path(temporary), currencies[seed % 3], memory=True)
                try:
                    archived = fixture.ledger.add_account("Archived own", "ASSET")
                    fixture.ledger.archive_account(archived.id)
                    with fixture.database.tx() as connection:
                        system = repo.add_account(connection, "ASSET", "System own", f"system own {seed}")
                        connection.execute("UPDATE account SET system = 1 WHERE id = ?", (system.id,))
                    own = [fixture.cash.id, fixture.card.id, archived.id, system.id]
                    expected: list[tuple[str, int, int]] = []
                    openings = (
                        ("2026-04-30", fixture.cash.id, fixture.equity.id, 1000 + seed),
                        ("2026-05-15", fixture.card.id, fixture.equity.id, -(seed % 17)),
                    )
                    for on_date, own_id, equity_id, amount in openings:
                        if amount:
                            fixture.add(on_date, [(own_id, amount), (equity_id, -amount)], "OPENING")
                            expected.extend(((on_date, own_id, amount), (on_date, equity_id, -amount)))
                    accounts = own + [fixture.income.id, fixture.food.id, fixture.equity.id]
                    dates = ("2026-04-30", "2026-05-01", "2026-05-15", "2026-05-31", "2026-06-01")
                    for index in range(24):
                        on_date = dates[index % len(dates)]
                        first, second = rng.sample(accounts, 2)
                        amount = rng.randrange(-5000, 5001) or 1
                        fixture.add(on_date, [(first, amount), (second, -amount)])
                        expected.extend(((on_date, first, amount), (on_date, second, -amount)))
                    for on_date, from_own, to_own in (
                        ("2026-05-02", fixture.cash.id, fixture.card.id),
                        ("2026-05-03", fixture.card.id, fixture.cash.id),
                    ):
                        fixture.add(on_date, [(from_own, -250), (to_own, 250)])
                        expected.extend(((on_date, from_own, -250), (on_date, to_own, 250)))
                    fixture.add("2026-05-04", [(fixture.cash.id, 125), (fixture.food.id, -125)])
                    expected.extend((("2026-05-04", fixture.cash.id, 125), ("2026-05-04", fixture.food.id, -125)))

                    report = ReportService(fixture.database).monthly_report("2026-05", include_charts=False)
                    own_ids = set(own)
                    start = sum(
                        amount for on_date, account, amount in expected if account in own_ids and on_date < "2026-05-01"
                    )
                    end = sum(
                        amount
                        for on_date, account, amount in expected
                        if account in own_ids and on_date <= "2026-05-31"
                    )
                    income = -sum(
                        amount
                        for on_date, account, amount in expected
                        if account == fixture.income.id and "2026-05-01" <= on_date <= "2026-05-31"
                    )
                    spending = sum(
                        amount
                        for on_date, account, amount in expected
                        if account == fixture.food.id and "2026-05-01" <= on_date <= "2026-05-31"
                    )
                    equity = -sum(
                        amount
                        for on_date, account, amount in expected
                        if account == fixture.equity.id and "2026-05-01" <= on_date <= "2026-05-31"
                    )
                    self.assertEqual((report.own_start, report.own_end), (start, end))
                    self.assertEqual((report.income, report.spending, report.equity_flow), (income, spending, equity))
                    self.assertEqual(report.net, income - spending + equity)
                    self.assertEqual(report.own_end - report.own_start, report.net)
                    self.assertEqual(report.identity_difference, 0)
                    self.assertEqual({row.account_id for row in report.accounts}, own_ids)
                    self.assertEqual(report.currency, currencies[seed % 3])
                finally:
                    fixture.close()

    def test_openings_period_boundaries_and_empty_month(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            fixture = ReportFixture(Path(temporary))
            try:
                fixture.add("2026-04-30", [(fixture.cash.id, 10000), (fixture.equity.id, -10000)], "OPENING")
                fixture.add("2026-05-01", [(fixture.cash.id, 20000), (fixture.income.id, -20000)])
                fixture.add("2026-05-15", [(fixture.cash.id, 3000), (fixture.equity.id, -3000)], "OPENING")
                fixture.add("2026-05-31", [(fixture.cash.id, -5000), (fixture.food.id, 5000)])
                fixture.add("2026-06-01", [(fixture.cash.id, 7000), (fixture.equity.id, -7000)], "OPENING")
                service = ReportService(fixture.database)
                may = service.monthly_report("2026-05", include_charts=False)
                self.assertEqual((may.first, may.last), ("2026-05-01", "2026-05-31"))
                self.assertEqual((may.own_start, may.own_end), (10000, 28000))
                self.assertEqual((may.income, may.spending, may.equity_flow, may.net), (20000, 5000, 3000, 18000))
                july = service.monthly_report("2026-07", include_charts=False)
                self.assertEqual((july.own_start, july.own_end), (35000, 35000))
                self.assertEqual((july.income, july.spending, july.equity_flow, july.net), (0, 0, 0, 0))
                self.assertEqual(len(july.history), 12)
                self.assertEqual(july.history[-1].month, "2026-07")
                self.assertTrue(all(item.income == 0 and item.spending == 0 for item in july.history[:-3]))
                with self.assertRaises(ValueError):
                    service.monthly_report("2026-13")
            finally:
                fixture.close()


class ReportPresentationTests(unittest.TestCase):
    def test_budget_carry_available_archived_categories_and_no_double_counting(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            fixture = ReportFixture(Path(temporary))
            try:
                budgets = BudgetService(fixture.database)
                budgets.set_budget(fixture.food.id, "2026-04", 10000, "SURPLUS", "FROM_NOW")
                fixture.add("2026-04-15", [(fixture.cash.id, -8000), (fixture.food.id, 8000)])
                fixture.add("2026-05-15", [(fixture.cash.id, -15000), (fixture.food.id, 15000)])
                fixture.add("2026-05-16", [(fixture.cash.id, 2000), (fixture.food.id, -2000)])
                fixture.add("2026-05-17", [(fixture.cash.id, -9999), (fixture.card.id, 9999)])
                fixture.ledger.archive_account(fixture.food.id)
                service = ReportService(fixture.database)
                may = service.monthly_report("2026-05", include_charts=False)
                row = next(row for row in may.categories if row.category_id == fixture.food.id)
                self.assertEqual((row.spent, row.budget, row.carry, row.available), (13000, 10000, 2000, -1000))
                self.assertEqual(may.spending, 13000)
                self.assertEqual(may.history[-1].spending, 13000)
                june = service.monthly_report("2026-06", include_charts=False)
                june_row = next(row for row in june.categories if row.category_id == fixture.food.id)
                self.assertEqual((june_row.spent, june_row.carry, june_row.available), (0, 0, 10000))
            finally:
                fixture.close()

    def test_escaped_offline_html_literal_dollar_charts_and_atomic_export(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            fixture = ReportFixture(root)
            try:
                dangerous = fixture.ledger.add_account('"><script>alert("$x$")</script>&', "EXPENSE")
                fixture.add("2026-05-10", [(fixture.cash.id, -1234), (dangerous.id, 1234)])
                with patch("socket.create_connection", side_effect=AssertionError("network used")):
                    report = ReportService(fixture.database).monthly_report("2026-05")
                    html = report_html(report)
                    destination = root / "monthly report.html"
                    receipt = write_report(destination, report)
                self.assertNotIn("<script>alert", html)
                self.assertIn("&lt;script&gt;", html)
                self.assertIn("&amp;", html)
                self.assertIn("$x$", html)
                self.assertNotIn("https://", html)
                self.assertEqual(html.count("data:image/png;base64,"), 2)
                self.assertIn("not encrypted", html.lower())
                self.assertEqual(receipt, "Saved report for May 2026")
                self.assertEqual(destination.read_text(encoding="utf-8"), html)
                self.assertFalse(Path(str(destination) + ".part").exists())
                self.assertTrue(report.timings.total_ms >= report.timings.query_ms)
                self.assertGreater(report.timings.chart_ms, 0)
            finally:
                fixture.close()

    def test_failed_export_preserves_old_file_and_removes_part(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            fixture = ReportFixture(root)
            try:
                report = ReportService(fixture.database).monthly_report("2026-05", include_charts=False)
                destination = root / "existing.html"
                destination.write_text("previous complete report", encoding="utf-8")
                with patch("pem.reporting.os.replace", side_effect=OSError("held by another program")):
                    with self.assertRaises(OSError):
                        write_report(destination, report)
                self.assertEqual(destination.read_text(encoding="utf-8"), "previous complete report")
                self.assertFalse(Path(str(destination) + ".part").exists())
            finally:
                fixture.close()

    def test_large_ledger_uses_bulk_queries_and_exposes_report_timings(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            fixture = ReportFixture(Path(temporary))
            try:
                with fixture.database.tx() as connection:
                    for index in range(3000):
                        on_date = f"2026-05-{index % 28 + 1:02d}"
                        repo.add_entry(
                            connection,
                            on_date,
                            "Bulk",
                            "",
                            [repo.SplitRow(fixture.cash.id, -10, ""), repo.SplitRow(fixture.food.id, 10, "")],
                        )
                report = ReportService(fixture.database).monthly_report("2026-05")
                self.assertEqual(report.spending, 30000)
                self.assertEqual(report.identity_difference, 0)
                self.assertLessEqual(report.timings.query_count, 8)
                self.assertGreaterEqual(report.timings.total_ms, report.timings.chart_ms)
                self.assertGreaterEqual(report.timings.query_ms, 0)
                self.assertEqual(
                    len(report.categories), len([a for a in fixture.ledger.list_accounts() if a.kind == "EXPENSE"])
                )
            finally:
                fixture.close()


if __name__ == "__main__":
    unittest.main()
