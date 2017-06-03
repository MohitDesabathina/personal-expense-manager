"""The only application database owner: one dedicated ledger thread."""

from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pem.audit import ActionLogger
from pem.backup import BackupDocument, BackupService, BackupSnapshot, RestoreReceipt
from pem.budgets import BudgetService
from pem.db import Database
from pem.importing import ImportPreview, ImportReceipt, ImportService
from pem.recurring import DuePage, RecurringService
from pem.reporting import MonthlyReport, ReportService
from pem.service import LedgerService, RegisterPage

IMPORT_ACTIONS = {"get_import_profile", "preview_import", "commit_import"}
BACKUP_ACTIONS = {"backup_snapshot", "restore_backup"}
BUDGET_ACTIONS = {"set_budget", "budget_for", "month_rows"}
REPORT_ACTIONS = {"monthly_report"}
RECURRING_ACTIONS = {
    "add_rule",
    "update_amounts",
    "change_schedule",
    "end_rule",
    "list_rules",
    "rule_details",
    "due",
    "post_due",
    "skip_due",
}


@dataclass(frozen=True)
class Job:
    action: str
    arguments: tuple[Any, ...]
    on_success: Callable[[Any], None]
    on_error: Callable[[Exception], None]


@dataclass(frozen=True)
class Response:
    job: Job
    result: Any = None
    error: Exception | None = None
    decimals: int | None = None


class LedgerWorker:
    def __init__(self, path: Path, currency: str = "USD") -> None:
        self.path = path
        self.currency = currency
        self.responses: queue.Queue[Response] = queue.Queue()
        self._jobs: queue.Queue[Job | None] = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="pem-ledger", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def submit(
        self,
        action: str,
        *arguments: Any,
        on_success: Callable[[Any], None],
        on_error: Callable[[Exception], None],
    ) -> None:
        self._jobs.put(Job(action, arguments, on_success, on_error))

    def close(self) -> None:
        self._jobs.put(None)
        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=10.0)

    def _run(self) -> None:
        database = Database(self.path)
        logger = ActionLogger(self.path.parent / "app.log")
        started = time.perf_counter()
        try:
            database.open()
            database.initialise(self.currency)
            service = LedgerService(database)
            backups = BackupService(database)
            imports = ImportService(database)
            budgets = BudgetService(database)
            recurring = RecurringService(database)
            reports = ReportService(database)
            logger.record("open_ledger", started, time.perf_counter(), "ok")
        except Exception as error:
            logger.record("open_ledger", started, time.perf_counter(), "error", error=error)
            self.responses.put(Response(Job("startup", (), lambda _value: None, lambda _error: None), error=error))
            database.close()
            logger.close()
            return
        while True:
            job = self._jobs.get()
            if job is None:
                break
            started = time.perf_counter()
            try:
                target: LedgerService | ImportService | BudgetService | RecurringService | ReportService | BackupService
                if job.action in IMPORT_ACTIONS:
                    target = imports
                elif job.action in BACKUP_ACTIONS:
                    target = backups
                elif job.action in BUDGET_ACTIONS:
                    target = budgets
                elif job.action in RECURRING_ACTIONS:
                    target = recurring
                elif job.action in REPORT_ACTIONS:
                    target = reports
                else:
                    target = service
                method = getattr(target, job.action)
                result = method(*job.arguments)
                # Use the opened book, never the creation default on a reopen.
                decimals = service.decimals() if job.action == "list_accounts" else None
                row_count = self._row_count(result)
                logger.record(job.action, started, time.perf_counter(), "ok", row_count=row_count)
                response = Response(job, result=result, decimals=decimals)
            except Exception as error:
                logger.record(job.action, started, time.perf_counter(), "error", error=error)
                response = Response(job, error=error)
            # Transfer the last callback reference to the Tk thread before it can
            # finish a dialog. Holding job until the next get can finalize Tk
            # variables on this worker during shutdown.
            del job
            self.responses.put(response)
            del response
        database.close()
        logger.close()

    @staticmethod
    def _row_count(result: Any) -> int | None:
        if isinstance(result, list):
            return len(result)
        if isinstance(result, RegisterPage):
            return len(result.rows)
        if isinstance(result, ImportPreview):
            return len(result.rows) + len(result.issues)
        if isinstance(result, ImportReceipt):
            return result.added + result.linked + result.already_there + result.left_out
        if isinstance(result, BackupSnapshot | BackupDocument | RestoreReceipt):
            return result.entries
        if isinstance(result, DuePage):
            return len(result.items)
        if isinstance(result, MonthlyReport):
            return len(result.accounts) + len(result.categories) + len(result.history)
        return None
