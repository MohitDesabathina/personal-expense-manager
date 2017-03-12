"""Privacy-safe action logging: metadata only, never exception text."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO


class ActionLogger:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._file: TextIO = self.path.open("a", encoding="utf-8")

    def record(
        self,
        action: str,
        started: float,
        finished: float,
        result: str,
        row_count: int | None = None,
        error: Exception | None = None,
    ) -> None:
        event = {
            "time": datetime.now(UTC).isoformat(),
            "action": action,
            "duration_ms": max(0, int((finished - started) * 1000)),
            "row_count": row_count,
            "result": result,
            "error_type": type(error).__name__ if error is not None else None,
            "sqlite_error": getattr(error, "sqlite_errorname", None) if error is not None else None,
            "code_location": "pem.worker",
        }
        if self._file.tell() >= 1_000_000:
            self._rotate()
        self._file.write(json.dumps(event, separators=(", ", ": ")) + "\n")
        self._file.flush()

    def _rotate(self) -> None:
        self._file.close()
        oldest = self.path.with_name(self.path.name + ".3")
        if oldest.exists():
            oldest.unlink()
        for index in (2, 1):
            source = self.path.with_name(self.path.name + f".{index}")
            if source.exists():
                os.replace(source, self.path.with_name(self.path.name + f".{index + 1}"))
        if self.path.exists():
            os.replace(self.path, self.path.with_name(self.path.name + ".1"))
        self._file = self.path.open("a", encoding="utf-8")

    def close(self) -> None:
        self._file.close()
