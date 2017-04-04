"""Instrumented file operations used inside the isolated file process.

The reporter is local to that process. Direct service calls have no reporter and
retain their ordinary synchronous behaviour.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

READ_SIZE = 1024 * 1024
Reporter = Callable[[str], None]
_reporter: Reporter | None = None


def set_file_reporter(reporter: Reporter | None) -> None:
    global _reporter
    _reporter = reporter


@contextmanager
def file_operation() -> Iterator[None]:
    """Mark one potentially blocking OS operation, not surrounding CPU work."""
    if _reporter is None:
        yield
        return
    _reporter("io-start")
    try:
        yield
    finally:
        _reporter("io-end")


def read_file_bytes(path: Path) -> bytes:
    """Read in chunks so a slow but progressing drive is not mistaken for a stall."""
    with file_operation():
        stream = path.open("rb")
    try:
        chunks: list[bytes] = []
        while True:
            with file_operation():
                chunk = stream.read(READ_SIZE)
            if not chunk:
                return b"".join(chunks)
            chunks.append(chunk)
    finally:
        with file_operation():
            stream.close()


def open_binary_writer(path: Path) -> BinaryIO:
    with file_operation():
        return path.open("wb")


def write_file_chunk(stream: BinaryIO, data: bytes) -> None:
    with file_operation():
        stream.write(data)


def flush_file(stream: BinaryIO, *, sync: bool) -> None:
    import os

    with file_operation():
        stream.flush()
        if sync:
            os.fsync(stream.fileno())


def close_file(stream: BinaryIO) -> None:
    with file_operation():
        stream.close()


def replace_file(source: Path, destination: Path, replace: Callable[[Path, Path], None]) -> None:
    with file_operation():
        replace(source, destination)
