"""Packaged offline end-to-end proof; executed with networking blocked by the test."""

from __future__ import annotations

import json
import socket
import sys
from datetime import date
from pathlib import Path


class BlockedSocket(socket.socket):
    def __init__(self, *args: object, **kwargs: object) -> None:
        raise RuntimeError("network blocked")


def blocked(*_args: object, **_kwargs: object) -> None:
    raise RuntimeError("network blocked")


socket.socket = BlockedSocket  # type: ignore[misc,assignment]
socket.create_connection = blocked  # type: ignore[assignment]

from pem.backup import BackupService, read_backup, write_backup  # noqa: E402
from pem.budgets import BudgetService  # noqa: E402
from pem.db import Database  # noqa: E402
from pem.importing import CsvProfile, ImportService  # noqa: E402
from pem.recurring import RecurringRuleInput, RecurringService, RuleSplit  # noqa: E402
from pem.reporting import ReportService, write_report  # noqa: E402
from pem.service import LedgerService  # noqa: E402

PASSWORD = "offline end to end password"


def main(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = data_dir / "ledger.db"
    database = Database(ledger_path)
    database.open()
    try:
        database.initialise("USD")
        ledger = LedgerService(database)
        cash = ledger.add_account("Offline Cash", "ASSET")
        food = ledger.add_account("Offline Groceries", "EXPENSE")
        entry = ledger.add_two_split_entry(
            "2026-05-03", "Offline typed merchant", "offline entry", cash.id, food.id, 12345
        )
        assert f"#{entry.transaction_id}" in entry.message

        statement = data_dir / "offline statement.csv"
        statement.write_text(
            "2026-05-04,-10.25,Offline Import One,OFFLINE-REF-1\n"
            "2026-05-05,-11.50,Offline Import Two,OFFLINE-REF-2\n",
            encoding="utf-8",
        )
        imports = ImportService(database)
        profile = CsvProfile(reference_column=3)
        first = imports.import_file(statement, cash.id, profile)
        second = imports.import_file(statement, cash.id, profile)
        assert (first.added, first.already_there) == (2, 0)
        assert (second.added, second.already_there) == (0, 2)

        budget_message = BudgetService(database).set_budget(food.id, "2026-05", 50000, "ALL", "FROM_NOW")
        assert "Offline Groceries" in budget_message

        recurring = RecurringService(database)
        rule = recurring.add_rule(
            RecurringRuleInput(
                "Offline recurring groceries",
                "WEEK",
                1,
                "2026-05-03",
                False,
                None,
                "Offline recurring merchant",
                "",
                (RuleSplit(cash.id, -2000), RuleSplit(food.id, 2000)),
            )
        )
        posted = recurring.post_due([(rule.rule_id, 0)], today=date(2026, 5, 3))
        skipped = recurring.skip_due([(rule.rule_id, 1)], today=date(2026, 5, 10))
        assert "Offline recurring groceries" in posted.message
        assert "Offline recurring groceries" in skipped

        report = ReportService(database).monthly_report("2026-05")
        report_message = write_report(data_dir / "offline report.html", report)
        assert report_message == "Saved report for May 2026"
        assert (data_dir / "offline report.html").stat().st_size > 1000

        backups = BackupService(database)
        snapshot = backups.snapshot()
        backup_path = data_dir / "offline backup.pemb"
        write_backup(backup_path, snapshot, PASSWORD)
        document = read_backup(backup_path, PASSWORD)
        ledger.add_two_split_entry(
            "2026-05-08", "Discard after backup", "", cash.id, food.id, 500
        )
        receipt = backups.restore(document)
        assert receipt.entries == snapshot.entries
        assert (data_dir / "ledger-before-restore.db").exists()
        assert ledger.book_check() == []
    finally:
        database.close()

    restarted = Database(ledger_path)
    restarted.open()
    try:
        assert restarted.book_check() == []
        payees = {row[0] for row in restarted.connection().execute("SELECT payee FROM txn")}
        assert "Offline typed merchant" in payees
        assert "Offline Import One" in payees
        assert "Offline recurring merchant" in payees
        assert "Discard after backup" not in payees
        entry_count = restarted.connection().execute("SELECT COUNT(*) FROM txn").fetchone()[0]
    finally:
        restarted.close()
    print("OFFLINE_E2E_OK " + json.dumps({"entries": entry_count, "reimport_already_there": second.already_there}))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
