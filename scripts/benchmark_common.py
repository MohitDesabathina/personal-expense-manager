"""Shared definitions for repeatable SPEC performance measurements."""

from __future__ import annotations

import json
import math
import os
import platform
import sqlite3
import sys
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

SEED = 20170102
ENTRIES = 100_000
TYPED_ENTRIES = 97_500
PRELOADED_IMPORT_ROWS = 2_500
IMPORT_ROWS = 5_000
CATEGORIES = 40
YEARS = 10
MONTH = "2025-12"
PASSWORD = "synthetic benchmark password"
PROFILE = {
    "reference_column": 3,
}

TARGETS: dict[str, dict[str, Any]] = {
    "save": {"samples": 500, "target_ms": 100, "statistic": "p95", "title": "Save one split entry"},
    "register": {"samples": 100, "target_ms": 200, "statistic": "p95", "title": "Open first 200 register rows"},
    "budget": {"samples": 100, "target_ms": 300, "statistic": "p95", "title": "Budget screen, 40 categories"},
    "report": {"samples": 100, "target_ms": 1500, "statistic": "p95", "title": "Monthly report with charts"},
    "import5000": {"samples": 100, "target_ms": 5000, "statistic": "p95", "title": "Import 5,000 rows"},
    "import1": {"samples": 500, "target_ms": 200, "statistic": "p95", "title": "Import one row"},
    "backup": {"samples": 100, "target_ms": 6000, "statistic": "p95", "title": "Encrypted backup with check"},
    "restore": {"samples": 100, "target_ms": 6000, "statistic": "p95", "title": "Encrypted restore"},
    "startup": {"samples": 100, "target_ms": 3000, "statistic": "p95", "title": "Run to usable Tk window"},
    "argon2-64": {"samples": 20, "target_ms": 1000, "statistic": "p95", "title": "Argon2id 64 MiB"},
    "argon2-256": {"samples": 20, "target_ms": 4000, "statistic": "p95", "title": "Argon2id 256 MiB"},
    "argon2-1024": {"samples": 20, "target_ms": 16000, "statistic": "p95", "title": "Argon2id 1,024 MiB"},
}


def nearest_rank(observations: list[int], percentile: int) -> int:
    if not observations:
        raise ValueError("No observations")
    ordered = sorted(observations)
    rank = math.ceil(len(ordered) * percentile / 100)
    return ordered[rank - 1]


def statistics(observations: list[int]) -> dict[str, int | float]:
    return {
        "p50_us": nearest_rank(observations, 50),
        "p95_us": nearest_rank(observations, 95),
        "p99_us": nearest_rank(observations, 99),
        "max_us": max(observations),
        "mean_us": sum(observations) / len(observations),
    }


def memory_bytes() -> int | None:
    if sys.platform != "win32":
        return None
    import ctypes

    class MemoryStatus(ctypes.Structure):
        _fields_ = [
            ("length", ctypes.c_ulong),
            ("memory_load", ctypes.c_ulong),
            ("total_physical", ctypes.c_ulonglong),
            ("available_physical", ctypes.c_ulonglong),
            ("total_page_file", ctypes.c_ulonglong),
            ("available_page_file", ctypes.c_ulonglong),
            ("total_virtual", ctypes.c_ulonglong),
            ("available_virtual", ctypes.c_ulonglong),
            ("available_extended_virtual", ctypes.c_ulonglong),
        ]

    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return int(status.total_physical)


def environment() -> dict[str, Any]:
    return {
        "recorded_at_utc": datetime.now(UTC).isoformat(),
        "repository_commit": os.environ.get("PEM_BENCHMARK_COMMIT", "d04520c"),
        "working_tree": "uncommitted benchmark slice; not a release commit or sign-off",
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": os.environ.get("PROCESSOR_IDENTIFIER", platform.processor()),
        "logical_cpu_count": os.cpu_count(),
        "physical_memory_bytes": memory_bytes(),
        "python": sys.version,
        "sqlite": sqlite3.sqlite_version,
        "pynacl": version("PyNaCl"),
        "matplotlib": version("matplotlib"),
    }


def dataset_metadata(data_dir: Path) -> dict[str, Any]:
    return json.loads((data_dir / "dataset.json").read_text(encoding="utf-8"))


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".part")
    temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def workload_payload(
    name: str,
    data_dir: Path,
    observations: list[int],
    command: list[str],
    *,
    exit_code: int = 0,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    target = TARGETS[name]
    stats = statistics(observations)
    payload: dict[str, Any] = {
        "schema_version": 1,
        "evidence_kind": (
            "final_benchmark_raw"
            if len(observations) == target["samples"]
            else "instrumentation_probe_not_final_benchmark"
        ),
        "workload": name,
        "title": target["title"],
        "seed": SEED,
        "dataset": dataset_metadata(data_dir),
        "environment": environment(),
        "command": command,
        "sample_count": len(observations),
        "required_sample_count": target["samples"],
        "target_statistic": target["statistic"],
        "target_ms": target["target_ms"],
        "units": "microseconds; nearest-rank percentiles",
        "raw_observations_us": observations,
        "statistics": stats,
        "pass": len(observations) == target["samples"] and stats["p95_us"] < target["target_ms"] * 1000,
        "process_exit_code": exit_code,
    }
    if extra:
        payload.update(extra)
    return payload
