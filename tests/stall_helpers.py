"""Picklable controlled file operations for spawned-process timeout tests."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from pem.backup import BackupDocument, BackupSnapshot
from pem.backup_worker import _read_backup_job, _write_backup_job
from pem.file_io import file_operation
from pem.file_worker import _read_csv_job
from pem.importing import CsvDocument, CsvProfile


def _block_forever() -> None:
    threading.Event().wait()


def controlled_csv(path: Path, profile: CsvProfile, decimals: int) -> CsvDocument:
    if path.name.startswith("slow-cpu"):
        # Must not count as an outstanding OS operation.
        end = time.monotonic() + 0.10
        while time.monotonic() < end:
            pass
    if path.name.startswith("stall"):
        with file_operation():
            _block_forever()
    return _read_csv_job(path, profile, decimals)


def controlled_backup_write(path: Path, snapshot: BackupSnapshot, password: str) -> int:
    if path.name.startswith("stall"):
        Path(str(path) + ".part").write_bytes(b"incomplete private sentinel")
        with file_operation():
            _block_forever()
    return _write_backup_job(path, snapshot, password)


def controlled_backup_read(path: Path, password: str) -> BackupDocument:
    if path.name.startswith("stall"):
        with file_operation():
            _block_forever()
    return _read_backup_job(path, password)
