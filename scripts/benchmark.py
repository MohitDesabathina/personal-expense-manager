"""Populate the SPEC ledger and run resumable performance workloads."""
# ruff: noqa: E402 -- direct script execution needs the repository root on sys.path.

from __future__ import annotations

import argparse
import csv
import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from nacl import pwhash

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pem import repo
from pem.backup import BackupService, read_backup, write_backup
from pem.budgets import BudgetService
from pem.db import Database
from pem.importing import CsvProfile, ImportDecision, ImportRequest, ImportService
from pem.reporting import ReportService
from pem.service import LedgerService
from scripts.benchmark_common import (
    CATEGORIES,
    ENTRIES,
    IMPORT_ROWS,
    MONTH,
    PASSWORD,
    PRELOADED_IMPORT_ROWS,
    SEED,
    TARGETS,
    TYPED_ENTRIES,
    dataset_metadata,
    environment,
    workload_payload,
    write_json,
)

MERCHANTS = ("Corner Market", "Transit", "Pharmacy", "Bookshop", "Cafe", "Hardware", "Grocer", "Bakery")


def csv_rows(count: int) -> list[tuple[str, str, str, str]]:
    return [
        (
            f"2025-12-{index % 28 + 1:02d}",
            f"-{index % 500 + 1}.00",
            f"{MERCHANTS[index % len(MERCHANTS)]} {index // len(MERCHANTS)}",
            f"PEM-BENCH-{index:05d}",
        )
        for index in range(count)
    ]


def write_csv(path: Path, rows: list[tuple[str, str, str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        csv.writer(stream).writerows(rows)


def prepare(data_dir: Path) -> None:
    metadata_path = data_dir / "dataset.json"
    if metadata_path.exists():
        metadata = dataset_metadata(data_dir)
        if metadata["entries"] != ENTRIES or metadata["categories"] != CATEGORIES:
            raise RuntimeError("Existing benchmark dataset does not match the SPEC workload")
        print(f"DATASET_REUSE entries={metadata['entries']} splits={metadata['splits']}", flush=True)
        return
    ledger_path = data_dir / "ledger.db"
    if ledger_path.exists():
        raise RuntimeError("ledger.db exists without dataset.json; move it aside before preparing")
    data_dir.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    database = Database(ledger_path)
    database.open()
    try:
        database.initialise()
        with database.tx() as connection:
            checking = repo.add_account(connection, "ASSET", "Benchmark Checking", "benchmark checking")
            savings = repo.add_account(connection, "ASSET", "Benchmark Savings", "benchmark savings")
            credit = repo.add_account(connection, "LIABILITY", "Benchmark Credit", "benchmark credit")
            cash = repo.add_account(connection, "ASSET", "Benchmark Cash", "benchmark cash")
            income = repo.add_account(connection, "INCOME", "Benchmark Income", "benchmark income")
            own = (checking, savings, credit, cash)
            categories = []
            for index in range(CATEGORIES):
                category = repo.add_account(
                    connection, "EXPENSE", f"Benchmark category {index:02d}", f"benchmark category {index:02d}"
                )
                categories.append(category)
                for month_index in range(120):
                    year = 2016 + month_index // 12
                    month = month_index % 12 + 1
                    mode = ("NONE", "SURPLUS", "ALL")[index % 3]
                    repo.upsert_budget(connection, category.id, f"{year}-{month:02d}", 10000 + index, mode)
            for index in range(TYPED_ENTRIES):
                month_index = index % 120
                year = 2016 + month_index // 12
                month = month_index % 12 + 1
                on_date = f"{year}-{month:02d}-{index % 28 + 1:02d}"
                payee = f"{MERCHANTS[index % len(MERCHANTS)]} {index // len(MERCHANTS)}"
                amount = index % 5000 + 100
                if index % 10 == 0:
                    splits = [repo.SplitRow(own[index % 4].id, amount, ""), repo.SplitRow(income.id, -amount, "")]
                elif index % 2 == 0:
                    splits = [
                        repo.SplitRow(own[index % 4].id, -amount, ""),
                        repo.SplitRow(categories[index % CATEGORIES].id, amount, ""),
                    ]
                else:
                    transferred = amount // 4
                    splits = [
                        repo.SplitRow(own[index % 4].id, -amount, ""),
                        repo.SplitRow(own[(index + 1) % 4].id, transferred, ""),
                        repo.SplitRow(categories[index % CATEGORIES].id, amount - transferred, ""),
                    ]
                repo.add_entry(connection, on_date, payee, "", splits)

        rows = csv_rows(IMPORT_ROWS)
        preload = data_dir / "import-preload-2500.csv"
        statement = data_dir / "import-5000.csv"
        write_csv(preload, rows[:PRELOADED_IMPORT_ROWS])
        write_csv(statement, rows)
        profile = CsvProfile(reference_column=3)
        request = ImportRequest(
            decisions={line: ImportDecision("ADD") for line in range(1, PRELOADED_IMPORT_ROWS + 1)}
        )
        receipt = ImportService(database).import_file(preload, checking.id, profile, request)
        if receipt.added != PRELOADED_IMPORT_ROWS:
            raise RuntimeError("Preload did not create exactly 2,500 imported entries")
        problems = database.book_check()
        if problems:
            raise RuntimeError(f"Benchmark book check failed: {len(problems)} problems")
        connection = database.connection()
        entries = connection.execute("SELECT COUNT(*) FROM txn").fetchone()[0]
        splits = connection.execute("SELECT COUNT(*) FROM split").fetchone()[0]
        if entries != ENTRIES:
            raise RuntimeError(f"Expected 100,000 entries, found {entries}")
        metadata = {
            "seed": SEED,
            "entries": entries,
            "splits": splits,
            "own_accounts": 4,
            "expense_categories_with_ten_year_budgets": CATEGORIES,
            "years": 10,
            "month": MONTH,
            "checking_id": checking.id,
            "savings_id": savings.id,
            "credit_id": credit.id,
            "cash_id": cash.id,
            "income_id": income.id,
            "first_category_id": categories[0].id,
            "preloaded_import_rows": PRELOADED_IMPORT_ROWS,
            "import_rows": IMPORT_ROWS,
            "import_sha256": hashlib.sha256(statement.read_bytes()).hexdigest(),
            "generation_seconds": time.perf_counter() - started,
            "environment": environment(),
        }
        write_json(metadata_path, metadata)
    finally:
        database.close()
    print(f"DATASET_READY entries={ENTRIES} splits={metadata['splits']} seconds={metadata['generation_seconds']:.3f}")


def require_dataset(data_dir: Path) -> dict[str, object]:
    metadata = dataset_metadata(data_dir)
    connection = sqlite3.connect(f"file:{(data_dir / 'ledger.db').as_posix()}?mode=ro", uri=True)
    try:
        entries = connection.execute("SELECT COUNT(*) FROM txn").fetchone()[0]
        splits = connection.execute("SELECT COUNT(*) FROM split").fetchone()[0]
    finally:
        connection.close()
    if entries != ENTRIES or splits != metadata["splits"]:
        raise RuntimeError(f"Benchmark dataset changed: entries={entries}, splits={splits}")
    return metadata


def timed(callable_: object) -> tuple[object, int]:
    started = time.perf_counter_ns()
    result = callable_()  # type: ignore[operator]
    return result, (time.perf_counter_ns() - started) // 1000


def run_service_workload(name: str, data_dir: Path, samples: int) -> list[int]:
    metadata = require_dataset(data_dir)
    path = data_dir / "ledger.db"
    observations: list[int] = []
    if name == "import5000":
        work = data_dir / "import-work.db"
        for _ in range(samples):
            for suffix in ("", "-journal"):
                Path(str(work) + suffix).unlink(missing_ok=True)
            shutil.copyfile(path, work)
            database = Database(work)
            database.open()
            try:
                service = ImportService(database)
                _receipt, elapsed = timed(
                    lambda service=service: service.import_file(
                        data_dir / "import-5000.csv",
                        int(metadata["checking_id"]),
                        CsvProfile(reference_column=3),
                    )
                )
                receipt = _receipt
                if (receipt.added, receipt.already_there) != (2500, 2500):  # type: ignore[attr-defined]
                    raise RuntimeError("Import workload did not preserve its half-present setup")
            finally:
                database.close()
            observations.append(elapsed)
        for suffix in ("", "-journal", ".lock"):
            Path(str(work) + suffix).unlink(missing_ok=True)
        return observations

    active_path = path
    one_row_work = data_dir / "import-one-work.db"
    if name == "import1":
        for suffix in ("", "-journal", ".lock"):
            Path(str(one_row_work) + suffix).unlink(missing_ok=True)
        shutil.copyfile(path, one_row_work)
        active_path = one_row_work
    database = Database(active_path)
    database.open()
    try:
        if name == "import1":
            with database.tx() as connection:
                connection.execute(
                    "DELETE FROM import_link WHERE import_row_id IN "
                    "(SELECT id FROM import_row WHERE account_id = ? AND bank_text LIKE 'One row %')",
                    (int(metadata["checking_id"]),),
                )
                connection.execute(
                    "DELETE FROM import_row WHERE account_id = ? AND bank_text LIKE 'One row %'",
                    (int(metadata["checking_id"]),),
                )
        ledger = LedgerService(database)
        if name == "save":
            for index in range(samples):
                receipt, elapsed = timed(
                    lambda index=index: ledger.add_two_split_entry(
                        "2025-12-15",
                        f"Benchmark save {index}",
                        "",
                        int(metadata["checking_id"]),
                        int(metadata["first_category_id"]),
                        12345,
                    )
                )
                observations.append(elapsed)
                ledger.delete_entry(receipt.transaction_id)  # type: ignore[attr-defined]
        elif name == "register":
            for _ in range(samples):
                page, elapsed = timed(
                    lambda: ledger.register_page(int(metadata["checking_id"]), page=1, page_size=200)
                )
                if len(page.rows) != 200:  # type: ignore[attr-defined]
                    raise RuntimeError("Register workload did not return 200 rows")
                observations.append(elapsed)
        elif name == "budget":
            service = BudgetService(database)
            for _ in range(samples):
                rows, elapsed = timed(lambda: service.month_rows(MONTH))
                budgeted = sum(row.budgeted for row in rows)  # type: ignore[union-attr]
                if budgeted != CATEGORIES:
                    raise RuntimeError(f"Budget workload returned {budgeted} budgeted categories")
                observations.append(elapsed)
        elif name == "report":
            service = ReportService(database)
            for _ in range(samples):
                report, elapsed = timed(lambda: service.monthly_report(MONTH))
                if report.identity_difference != 0 or not report.spending_chart or not report.history_chart:  # type: ignore[attr-defined]
                    raise RuntimeError("Report workload failed its identity or chart check")
                observations.append(elapsed)
        elif name == "import1":
            service = ImportService(database)
            statement = data_dir / "import-one.csv"
            for index in range(samples):
                write_csv(
                    statement,
                    [("2025-12-15", "-1.00", f"One row {index}", f"PEM-ONE-{SEED}-{index}")],
                )
                receipt, elapsed = timed(
                    lambda service=service: service.import_file(
                        statement, int(metadata["checking_id"]), CsvProfile(reference_column=3)
                    )
                )
                if receipt.added != 1:  # type: ignore[attr-defined]
                    raise RuntimeError("One-row import did not add exactly one entry")
                observations.append(elapsed)
                ledger.delete_entry(receipt.transaction_ids[0])  # type: ignore[attr-defined]
        elif name == "backup":
            service = BackupService(database)
            destination = data_dir / "checked.pemb"
            for _ in range(samples):
                def complete() -> int:
                    snapshot = service.snapshot()
                    return write_backup(destination, snapshot, PASSWORD)

                entries, elapsed = timed(complete)
                if entries != ENTRIES:
                    raise RuntimeError("Backup workload did not check every entry")
                observations.append(elapsed)
        elif name == "restore":
            service = BackupService(database)
            destination = data_dir / "restore.pemb"
            write_backup(destination, service.snapshot(), PASSWORD)
            for _ in range(samples):
                def complete() -> int:
                    document = read_backup(destination, PASSWORD)
                    return service.restore(document).entries

                entries, elapsed = timed(complete)
                if entries != ENTRIES:
                    raise RuntimeError("Restore workload did not restore every entry")
                observations.append(elapsed)
        else:
            raise ValueError(name)
    finally:
        database.close()
    if name == "import1":
        for suffix in ("", "-journal", ".lock"):
            Path(str(one_row_work) + suffix).unlink(missing_ok=True)
    return observations


def run_startup(data_dir: Path, samples: int) -> tuple[list[int], list[int]]:
    require_dataset(data_dir)
    observations: list[int] = []
    exit_codes: list[int] = []
    environment_ = os.environ.copy()
    environment_["MPLCONFIGDIR"] = str(data_dir / "matplotlib")
    environment_["PYTHONDONTWRITEBYTECODE"] = "1"
    for _ in range(samples):
        command = [sys.executable, "-m", "pem", "--smoke", "--data-dir", str(data_dir)]
        started = time.perf_counter_ns()
        completed = subprocess.run(command, capture_output=True, text=True, env=environment_, timeout=60, check=False)
        observations.append((time.perf_counter_ns() - started) // 1000)
        exit_codes.append(completed.returncode)
        if completed.returncode != 0 or "SMOKE_OK" not in completed.stdout:
            raise RuntimeError(f"Startup failed: {completed.returncode}: {completed.stdout}{completed.stderr}")
    return observations, exit_codes


def run_argon2(name: str, samples: int) -> list[int]:
    memory_mib = int(name.removeprefix("argon2-"))
    observations: list[int] = []
    for index in range(samples):
        salt = hashlib.sha256(f"{SEED}:{memory_mib}:{index}".encode()).digest()[:16]
        started = time.perf_counter_ns()
        key = pwhash.argon2id.kdf(32, PASSWORD.encode(), salt, opslimit=3, memlimit=memory_mib * 1024 * 1024)
        observations.append((time.perf_counter_ns() - started) // 1000)
        if len(key) != 32:
            raise RuntimeError("Argon2id returned the wrong key size")
    return observations


def run(options: argparse.Namespace) -> None:
    name = options.workload
    samples = options.samples or TARGETS[name]["samples"]
    if samples < 1:
        raise ValueError("samples must be positive")
    extra: dict[str, object] = {}
    if name == "startup":
        observations, exit_codes = run_startup(options.data_dir, samples)
        extra["child_exit_codes"] = exit_codes
    elif name.startswith("argon2-"):
        require_dataset(options.data_dir)
        observations = run_argon2(name, samples)
    else:
        observations = run_service_workload(name, options.data_dir, samples)
    command = [sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]]
    payload = workload_payload(name, options.data_dir, observations, command, extra=extra)
    output = options.output or options.data_dir / "raw" / f"{name}.json"
    write_json(output, payload)
    stats = payload["statistics"]
    print(
        f"{name} exit=0 n={samples} p50={stats['p50_us'] / 1000:.3f}ms "
        f"p95={stats['p95_us'] / 1000:.3f}ms p99={stats['p99_us'] / 1000:.3f}ms "
        f"max={stats['max_us'] / 1000:.3f}ms pass={payload['pass']}",
        flush=True,
    )


def collect(data_dir: Path) -> None:
    results = {}
    for name in TARGETS:
        path = data_dir / "raw" / f"{name}.json"
        if path.exists():
            results[name] = __import__("json").loads(path.read_text(encoding="utf-8"))
    heartbeat = data_dir / "raw" / "heartbeat.json"
    if heartbeat.exists():
        results["heartbeat"] = __import__("json").loads(heartbeat.read_text(encoding="utf-8"))
    payload = {
        "evidence_kind": "final_benchmark_collection",
        "environment": environment(),
        "dataset": dataset_metadata(data_dir),
        "results": results,
    }
    write_json(data_dir / "benchmark-results.json", payload)
    print(f"COLLECTED {len(results)} workloads")


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="action", required=True)
    prepare_parser = subparsers.add_parser("prepare")
    prepare_parser.add_argument("--data-dir", type=Path, default=Path(".runtime/benchmark"))
    run_parser = subparsers.add_parser("run")
    run_parser.add_argument("workload", choices=list(TARGETS))
    run_parser.add_argument("--data-dir", type=Path, default=Path(".runtime/benchmark"))
    run_parser.add_argument("--samples", type=int)
    run_parser.add_argument("--output", type=Path)
    collect_parser = subparsers.add_parser("collect")
    collect_parser.add_argument("--data-dir", type=Path, default=Path(".runtime/benchmark"))
    options = parser.parse_args(arguments)
    if options.action == "prepare":
        prepare(options.data_dir)
    elif options.action == "run":
        run(options)
    else:
        collect(options.data_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
