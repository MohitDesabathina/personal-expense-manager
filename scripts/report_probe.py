"""Scalable monthly-report timing probe; this is instrumentation, not release evidence."""

from __future__ import annotations

import argparse
import json
import platform
import sqlite3
import sys
import tempfile
from pathlib import Path

from pem import repo
from pem.db import Database
from pem.reporting import ReportService


def nearest_rank(observations: list[int], percentile: int) -> int:
    if not observations:
        raise ValueError("No observations")
    ordered = sorted(observations)
    rank = (len(ordered) * percentile + 99) // 100
    return ordered[rank - 1]


def percentiles(observations: list[int]) -> dict[str, int]:
    return {f"p{percentile}": nearest_rank(observations, percentile) for percentile in (50, 95, 99)}


def populated_database(root: Path, entries: int, categories: int) -> Database:
    database = Database(root / "report-probe.db")
    database.open()
    database.initialise()
    with database.tx() as connection:
        cash = repo.add_account(connection, "ASSET", "Probe cash", "probe cash")
        income = repo.add_account(connection, "INCOME", "Probe income", "probe income")
        expense_ids = []
        for index in range(categories):
            category = repo.add_account(
                connection, "EXPENSE", f"Probe category {index:02d}", f"probe category {index:02d}"
            )
            expense_ids.append(category.id)
            for month_index in range(120):
                year = 2016 + month_index // 12
                month = month_index % 12 + 1
                repo.upsert_budget(connection, category.id, f"{year}-{month:02d}", 10000 + index, "SURPLUS")
        for index in range(entries):
            month_index = index % 120
            year = 2016 + month_index // 12
            month = month_index % 12 + 1
            on_date = f"{year}-{month:02d}-{index % 28 + 1:02d}"
            if index % 5 == 0:
                splits = [repo.SplitRow(cash.id, 25, ""), repo.SplitRow(income.id, -25, "")]
            else:
                splits = [
                    repo.SplitRow(cash.id, -25, ""),
                    repo.SplitRow(expense_ids[index % categories], 25, ""),
                ]
            repo.add_entry(connection, on_date, "Synthetic probe", "", splits)
    return database


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entries", type=int, default=100_000)
    parser.add_argument("--categories", type=int, default=40)
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--output", type=Path, default=Path(".runtime/report-probe.json"))
    options = parser.parse_args(arguments)
    if options.entries < 1 or options.categories < 1 or options.samples < 1:
        parser.error("entries, categories and samples must be positive")
    with tempfile.TemporaryDirectory() as temporary:
        database = populated_database(Path(temporary), options.entries, options.categories)
        try:
            service = ReportService(database)
            reports = [service.monthly_report("2025-12") for _ in range(options.samples)]
            if any(report.identity_difference for report in reports):
                raise RuntimeError("Report identity failed")
            totals = [report.timings.total_ms for report in reports]
            queries = [report.timings.query_ms for report in reports]
            budgets = [report.timings.budget_ms for report in reports]
            charts = [report.timings.chart_ms for report in reports]
            payload = {
                "evidence_kind": "instrumentation_probe_not_final_benchmark",
                "python": sys.version,
                "sqlite": sqlite3.sqlite_version,
                "platform": platform.platform(),
                "entries": options.entries,
                "categories": options.categories,
                "samples": options.samples,
                "target_total_ms": 1500,
                "raw": {"total_ms": totals, "query_ms": queries, "budget_ms": budgets, "chart_ms": charts},
                "nearest_rank": {
                    "total_ms": percentiles(totals),
                    "query_ms": percentiles(queries),
                    "budget_ms": percentiles(budgets),
                    "chart_ms": percentiles(charts),
                },
            }
            options.output.parent.mkdir(parents=True, exist_ok=True)
            options.output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        finally:
            database.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
