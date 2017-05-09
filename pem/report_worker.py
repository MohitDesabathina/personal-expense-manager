"""HTML report writes stay off both the Tk thread and the ledger thread."""

from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pem.audit import ActionLogger
from pem.reporting import MonthlyReport, write_report


@dataclass(frozen=True)
class ReportFileJob:
    path: Path
    report: MonthlyReport
    on_success: Callable[[str], None]
    on_error: Callable[[Exception], None]


@dataclass(frozen=True)
class ReportFileResponse:
    job: ReportFileJob
    message: str | None = None
    error: Exception | None = None


class ReportFileWorker:
    def __init__(self, ledger_path: Path) -> None:
        self.responses: queue.Queue[ReportFileResponse] = queue.Queue()
        self._jobs: queue.Queue[ReportFileJob | None] = queue.Queue()
        self._ledger_path = ledger_path
        self._thread = threading.Thread(target=self._run, name="pem-report-file", daemon=True)

    def start(self) -> None:
        if not self._thread.is_alive():
            self._thread.start()

    def submit(
        self,
        path: Path,
        report: MonthlyReport,
        on_success: Callable[[str], None],
        on_error: Callable[[Exception], None],
    ) -> None:
        self._jobs.put(ReportFileJob(path, report, on_success, on_error))

    def close(self) -> None:
        self._jobs.put(None)
        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=10.0)

    def _run(self) -> None:
        logger = ActionLogger(self._ledger_path.parent / "app.log")
        while True:
            job = self._jobs.get()
            if job is None:
                break
            started = time.perf_counter()
            try:
                message = write_report(job.path, job.report)
                logger.record("save_report", started, time.perf_counter(), "ok", row_count=1)
                self.responses.put(ReportFileResponse(job, message=message))
            except Exception as error:
                logger.record("save_report", started, time.perf_counter(), "error", error=error)
                self.responses.put(ReportFileResponse(job, error=error))
        logger.close()
