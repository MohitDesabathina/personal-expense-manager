"""Cancellable spawned-process execution for potentially stalled file I/O.

A deadline applies only between io-start and io-end events from the child. CPU
work has no total-runtime deadline. A stalled child is killed and joined before
control returns, so no abandoned writer can later touch a partial output.
"""

from __future__ import annotations

import multiprocessing as mp
import threading
import time
from collections.abc import Callable
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from pathlib import Path
from typing import TypeVar, cast

from pem.file_io import set_file_reporter

T = TypeVar("T")
Operation = Callable[..., T]


class FileOperationError(OSError):
    pass


class FileOperationTimeout(TimeoutError):
    def __init__(self) -> None:
        super().__init__(
            "The file drive stopped responding for 30 seconds. Reconnect the drive or choose another file, "
            "then try again. Your ledger was not changed. A backup save may already have completed; "
            "check the backup before trying again."
        )


class FileOperationCancelled(OSError):
    def __init__(self) -> None:
        super().__init__("File operation cancelled; nothing was changed.")


def _child_main(connection: Connection) -> None:
    def report(phase: str) -> None:
        connection.send((phase,))

    set_file_reporter(report)
    try:
        while True:
            try:
                message = connection.recv()
            except EOFError:
                return
            if message[0] == "stop":
                return
            _run, operation, arguments = message
            try:
                result = operation(*arguments)
                connection.send(("result", result))
            except Exception as error:
                try:
                    connection.send(("error", error))
                except Exception:
                    connection.send(
                        (
                            "error",
                            FileOperationError(
                                "The file action could not be completed. Check the drive and try again."
                            ),
                        )
                    )
    finally:
        set_file_reporter(None)
        connection.close()


class IsolatedFileExecutor:
    """One reusable child per file worker; a stalled child is replaced next time."""

    def __init__(self) -> None:
        self._context = mp.get_context("spawn")
        self._process: BaseProcess | None = None
        self._connection: Connection | None = None

    def _start(self) -> None:
        parent, child = self._context.Pipe(duplex=True)
        process: BaseProcess = self._context.Process(target=_child_main, args=(child,), name="pem-file-io")
        process.daemon = True
        try:
            process.start()
        except BaseException:
            parent.close()
            child.close()
            raise
        child.close()
        self._process = process
        self._connection = cast(Connection, parent)

    def _discard(self) -> None:
        if self._connection is not None:
            self._connection.close()
        if self._process is not None and not self._process.is_alive():
            self._process.close()
        self._connection = None
        self._process = None

    def _stop_active(self) -> None:
        process = self._process
        if process is not None and process.is_alive():
            process.kill()
            process.join(timeout=5.0)
            if process.is_alive():
                self._discard()
                raise FileOperationError("The stalled file process could not be stopped. Restart the application.")
        self._discard()

    def execute(
        self,
        operation: Operation[T],
        *arguments: object,
        deadline: float = 30.0,
        cancel: threading.Event | None = None,
    ) -> T:
        if self._process is None or not self._process.is_alive() or self._connection is None:
            self._discard()
            self._start()
        connection = self._connection
        process = self._process
        assert connection is not None and process is not None
        try:
            connection.send(("run", operation, arguments))
        except (BrokenPipeError, EOFError, OSError) as error:
            self._stop_active()
            raise FileOperationError("The file worker could not be started. Check the drive and try again.") from error
        waiting_for_io = False
        io_deadline = 0.0
        while True:
            if cancel is not None and cancel.is_set():
                self._stop_active()
                raise FileOperationCancelled()
            now = time.monotonic()
            if waiting_for_io and now >= io_deadline:
                self._stop_active()
                raise FileOperationTimeout()
            remaining = io_deadline - now if waiting_for_io else 0.05
            try:
                ready = connection.poll(max(0.001, min(0.05, remaining)))
                if not ready:
                    if not process.is_alive() and not connection.poll(0):
                        raise EOFError
                    continue
                message = connection.recv()
            except (EOFError, BrokenPipeError, OSError) as error:
                self._stop_active()
                raise FileOperationError(
                    "The file action ended unexpectedly. Check the drive and try again. Nothing was changed."
                ) from error
            kind = message[0]
            if kind == "io-start":
                waiting_for_io = True
                io_deadline = time.monotonic() + deadline
            elif kind == "io-end":
                waiting_for_io = False
            elif kind == "result":
                return cast(T, message[1])
            elif kind == "error":
                raise message[1]

    def close(self) -> None:
        process = self._process
        connection = self._connection
        if process is None or connection is None:
            self._discard()
            return
        try:
            if process.is_alive():
                connection.send(("stop",))
                process.join(timeout=2.0)
        except (BrokenPipeError, EOFError, OSError):
            pass
        self._stop_active()


def remove_partial(path: Path) -> None:
    """Best-effort cleanup after the child has exited; never expose a path in an error."""
    try:
        Path(str(path) + ".part").unlink(missing_ok=True)
    except OSError:
        pass
