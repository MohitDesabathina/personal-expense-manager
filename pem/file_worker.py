"""CSV file work stays off both the Tk thread and the ledger thread."""

from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pem.audit import ActionLogger
from pem.file_process import IsolatedFileExecutor
from pem.importing import CsvDocument, CsvProfile, read_csv


def _read_csv_job(path: Path, profile: CsvProfile, decimals: int) -> CsvDocument:
    try:
        return read_csv(path, profile, decimals)
    except OSError as error:
        raise ValueError(
            "Could not read the CSV file. Check the drive and file permissions, then try again."
        ) from error


@dataclass(frozen=True)
class FileJob:
    path: Path
    profile: CsvProfile
    decimals: int
    on_success: Callable[[CsvDocument], None]
    on_error: Callable[[Exception], None]


@dataclass(frozen=True)
class FileResponse:
    job: FileJob
    document: CsvDocument | None = None
    error: Exception | None = None


class CsvFileWorker:
    def __init__(
        self,
        ledger_path: Path,
        *,
        file_deadline: float = 30.0,
        read_operation: Callable[[Path, CsvProfile, int], CsvDocument] = _read_csv_job,
    ) -> None:
        self.responses: queue.Queue[FileResponse] = queue.Queue()
        self._jobs: queue.Queue[FileJob | None] = queue.Queue()
        self._ledger_path = ledger_path
        self._file_deadline = file_deadline
        self._read_operation = read_operation
        self._cancel = threading.Event()
        self._executor = IsolatedFileExecutor()
        self._thread = threading.Thread(target=self._run, name="pem-csv-file", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def submit(
        self,
        path: Path,
        profile: CsvProfile,
        decimals: int,
        on_success: Callable[[CsvDocument], None],
        on_error: Callable[[Exception], None],
    ) -> None:
        self._jobs.put(FileJob(path, profile, decimals, on_success, on_error))

    def close(self) -> None:
        self._cancel.set()
        self._jobs.put(None)
        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=10.0)

    def _run(self) -> None:
        logger = ActionLogger(self._ledger_path.parent / "app.log")
        try:
            while True:
                job = self._jobs.get()
                if job is None:
                    break
                started = time.perf_counter()
                try:
                    document = self._executor.execute(
                        self._read_operation,
                        job.path,
                        job.profile,
                        job.decimals,
                        deadline=self._file_deadline,
                        cancel=self._cancel,
                    )
                    logger.record(
                        "read_csv",
                        started,
                        time.perf_counter(),
                        "ok",
                        row_count=len(document.rows) + len(document.issues),
                    )
                    self.responses.put(FileResponse(job, document=document))
                except Exception as error:
                    logger.record("read_csv", started, time.perf_counter(), "error", error=error)
                    self.responses.put(FileResponse(job, error=error))
        finally:
            self._executor.close()
            logger.close()
