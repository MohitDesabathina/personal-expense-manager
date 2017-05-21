"""Encrypted backup file work stays off Tk and the ledger thread."""

from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pem.audit import ActionLogger
from pem.backup import BackupDocument, BackupError, BackupSnapshot, read_backup, write_backup
from pem.file_io import file_operation
from pem.file_process import IsolatedFileExecutor, remove_partial


def _write_backup_job(path: Path, snapshot: BackupSnapshot, password: str) -> int:
    return write_backup(path, snapshot, password)


def _read_backup_job(path: Path, password: str) -> BackupDocument:
    return read_backup(path, password)


def _delete_safety_job(path: Path) -> str:
    with file_operation():
        exists = path.exists()
    if not exists:
        raise BackupError("There is no safety copy to delete")
    try:
        with file_operation():
            path.unlink()
    except OSError as error:
        raise BackupError("Safety copy could not be deleted") from error
    return "Deleted safety copy ledger-before-restore.db"


@dataclass(frozen=True)
class BackupFileJob:
    action: str
    path: Path
    on_success: Callable[[Any], None]
    on_error: Callable[[Exception], None]
    password: str = field(default="", repr=False)
    snapshot: BackupSnapshot | None = field(default=None, repr=False)


@dataclass(frozen=True)
class BackupFileResponse:
    job: BackupFileJob
    result: Any = None
    error: Exception | None = None


class BackupFileWorker:
    def __init__(
        self,
        ledger_path: Path,
        *,
        file_deadline: float = 30.0,
        write_operation: Callable[[Path, BackupSnapshot, str], int] = _write_backup_job,
        read_operation: Callable[[Path, str], BackupDocument] = _read_backup_job,
    ) -> None:
        self.responses: queue.Queue[BackupFileResponse] = queue.Queue()
        self._jobs: queue.Queue[BackupFileJob | None] = queue.Queue()
        self._ledger_path = ledger_path
        self._file_deadline = file_deadline
        self._write_operation = write_operation
        self._read_operation = read_operation
        self._cancel = threading.Event()
        self._executor = IsolatedFileExecutor()
        self._thread = threading.Thread(target=self._run, name="pem-backup-file", daemon=True)

    def start(self) -> None:
        if not self._thread.is_alive():
            self._thread.start()

    def submit_backup(
        self,
        path: Path,
        snapshot: BackupSnapshot,
        password: str,
        on_success: Callable[[int], None],
        on_error: Callable[[Exception], None],
    ) -> None:
        self._jobs.put(BackupFileJob("save_backup", path, on_success, on_error, password, snapshot))

    def submit_read(
        self,
        path: Path,
        password: str,
        on_success: Callable[[BackupDocument], None],
        on_error: Callable[[Exception], None],
    ) -> None:
        self._jobs.put(BackupFileJob("read_backup", path, on_success, on_error, password))

    def submit_delete_safety(
        self,
        path: Path,
        on_success: Callable[[str], None],
        on_error: Callable[[Exception], None],
    ) -> None:
        self._jobs.put(BackupFileJob("delete_safety_copy", path, on_success, on_error))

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
                    if job.action == "save_backup":
                        if job.snapshot is None:
                            raise BackupError("Backup snapshot is missing")
                        try:
                            result: Any = self._executor.execute(
                                self._write_operation,
                                job.path,
                                job.snapshot,
                                job.password,
                                deadline=self._file_deadline,
                                cancel=self._cancel,
                            )
                        except Exception:
                            remove_partial(job.path)
                            raise
                        row_count = result
                    elif job.action == "read_backup":
                        result = self._executor.execute(
                            self._read_operation,
                            job.path,
                            job.password,
                            deadline=self._file_deadline,
                            cancel=self._cancel,
                        )
                        row_count = result.entries
                    elif job.action == "delete_safety_copy":
                        result = self._executor.execute(
                            _delete_safety_job, job.path, deadline=self._file_deadline, cancel=self._cancel
                        )
                        row_count = 1
                    else:
                        raise BackupError("Unknown backup file action")
                    logger.record(job.action, started, time.perf_counter(), "ok", row_count=row_count)
                    self.responses.put(BackupFileResponse(job, result=result))
                except Exception as error:
                    logger.record(job.action, started, time.perf_counter(), "error", error=error)
                    self.responses.put(BackupFileResponse(job, error=error))
        finally:
            self._executor.close()
            logger.close()
