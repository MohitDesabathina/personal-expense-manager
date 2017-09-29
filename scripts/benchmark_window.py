"""Measure real Tk import and backup responsiveness on the populated ledger."""
# ruff: noqa: E402 -- direct script execution needs the repository root on sys.path.

from __future__ import annotations

import argparse
import shutil
import sys
import time
import tkinter as tk
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pem.backup import BackupDocument
from pem.db import Database
from pem.importing import ImportReceipt
from pem.ui import ExpenseManager
from pem.worker import LedgerWorker
from scripts.benchmark import require_dataset
from scripts.benchmark_common import ENTRIES, PASSWORD, SEED, dataset_metadata, environment, statistics, write_json

HEARTBEAT_MS = 20
REQUIRED_RUNS = 10
FREEZE_TARGET_US = 100_000


class BenchmarkExpenseManager(ExpenseManager):
    """Use the production workflows and observe their completion callbacks."""

    def __init__(self, root: tk.Tk, worker: LedgerWorker, controller: WindowBenchmark) -> None:
        self.controller = controller
        super().__init__(root, worker)

    def _import_added(self, receipt: ImportReceipt) -> None:
        super()._import_added(receipt)
        self.controller.import_completed(receipt)

    def _backup_saved(self, path: Path, entries: int) -> None:
        super()._backup_saved(path, entries)
        self.controller.backup_completed(entries)


class WindowBenchmark:
    def __init__(self, data_dir: Path, runs: int) -> None:
        self.data_dir = data_dir
        self.runs = runs
        self.work_dir = data_dir / "window"
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.ledger_path = self.work_dir / "ledger.db"
        for suffix in ("", "-journal", ".lock"):
            Path(str(self.ledger_path) + suffix).unlink(missing_ok=True)
        shutil.copyfile(data_dir / "ledger.db", self.ledger_path)
        self.baseline = BackupDocument((data_dir / "ledger.db").read_bytes(), ENTRIES)
        self.backup_path = self.work_dir / "window.pemb"
        self.root = tk.Tk()
        self.worker = LedgerWorker(self.ledger_path)
        self.app = BenchmarkExpenseManager(self.root, self.worker, self)
        self.phase = "starting"
        self.run_index = 0
        self.import_index = 0
        self.backup_index = 0
        self.import_durations_us: list[int] = []
        self.backup_durations_us: list[int] = []
        self.import_gaps_us: list[int] = []
        self.backup_gaps_us: list[int] = []
        self.import_stages: list[str] = []
        self.backup_stages: list[str] = []
        self.active_gaps: list[int] | None = None
        self.active_stages: list[str] | None = None
        self.last_heartbeat_ns = 0
        self.run_started_ns = 0
        self.dialog_committed = False
        self.failures: list[str] = []
        self.closed = False
        self.deadline = time.monotonic() + 3600
        self.root.after(HEARTBEAT_MS, self.heartbeat)
        self.root.after(25, self.tick)

    def fail(self, error: Exception | str) -> None:
        self.failures.append(str(error))
        self.close()

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        self.active_gaps = None
        self.app.close()

    def start_timed_run(self, gaps: list[int], stages: list[str]) -> None:
        self.active_gaps = gaps
        self.active_stages = stages
        self.last_heartbeat_ns = time.perf_counter_ns()
        self.run_started_ns = self.last_heartbeat_ns

    def stop_timed_run(self) -> int:
        elapsed = (time.perf_counter_ns() - self.run_started_ns) // 1000
        self.active_gaps = None
        self.active_stages = None
        return elapsed

    def heartbeat(self) -> None:
        if self.closed:
            return
        now = time.perf_counter_ns()
        if self.active_gaps is not None:
            self.active_gaps.append((now - self.last_heartbeat_ns) // 1000)
            if self.active_stages is not None:
                self.active_stages.append(self.app.status.get())
            self.last_heartbeat_ns = now
        self.root.after(HEARTBEAT_MS, self.heartbeat)

    def tick(self) -> None:
        if self.closed:
            return
        try:
            if time.monotonic() >= self.deadline:
                raise TimeoutError(f"Window benchmark timed out in {self.phase}")
            if self.phase == "starting":
                if self.app._ready and self.app._agg_ready and self.app.budget_rows:
                    self.phase = "import"
                    self.start_import()
            elif self.phase == "import":
                if self.app.import_profile_dialog is not None:
                    self.app.import_profile_dialog.reference_column.set("4")
                    self.app.import_profile_dialog.save()
                elif (
                    self.app.import_dialog is not None
                    and not self.dialog_committed
                    and str(self.app.import_dialog.import_button.cget("state")) != "disabled"
                ):
                    dialog = self.app.import_dialog
                    possible = [
                        str(row.line)
                        for row in dialog.preview.rows
                        if row.status in ("REFERENCE_CHANGED", "POSSIBLE_MATCH")
                    ]
                    if possible:
                        dialog.tree.selection_set(possible)
                        dialog._add()
                    self.dialog_committed = True
                    dialog.commit()
            elif self.phase == "backup":
                if self.app.backup_dialog is not None:
                    self.app.backup_dialog.password.set(PASSWORD)
                    self.app.backup_dialog.confirmation.set(PASSWORD)
                    self.app.backup_dialog.save()
            self.root.after(5, self.tick)
        except Exception as error:
            self.fail(f"{type(error).__name__}: {error}")

    def start_import(self) -> None:
        self.phase = "import"
        self.dialog_committed = False
        self.app.register_account.set("Benchmark Checking [ASSET]")
        self.start_timed_run(self.import_gaps_us, self.import_stages)
        self.app._new_import()

    def import_completed(self, receipt: ImportReceipt) -> None:
        if self.phase != "import":
            raise RuntimeError("Unexpected import completion")
        self.import_durations_us.append(self.stop_timed_run())
        if (receipt.added, receipt.already_there) != (2500, 2500):
            raise RuntimeError("Real-Tk import did not preserve its half-present setup")
        self.import_index += 1
        self.phase = "reset"
        self.worker.submit(
            "restore_backup",
            self.baseline,
            on_success=self.on_reset_success,
            on_error=self.fail,
        )

    def on_reset_success(self, _receipt: object) -> None:
        """The only state transition permitted after an asynchronous baseline reset."""
        if self.phase != "reset":
            raise RuntimeError("Unexpected baseline reset completion")
        if self.import_index < self.runs:
            self.start_import()
        else:
            self.phase = "backup"
            self.start_backup()

    def start_backup(self) -> None:
        self.phase = "backup"
        self.start_timed_run(self.backup_gaps_us, self.backup_stages)
        self.app._new_backup()

    def backup_completed(self, entries: int) -> None:
        if self.phase != "backup":
            raise RuntimeError("Unexpected backup completion")
        self.backup_durations_us.append(self.stop_timed_run())
        if entries != ENTRIES:
            raise RuntimeError("Real-Tk backup did not check every entry")
        self.backup_index += 1
        if self.backup_index < self.runs:
            self.start_backup()
        else:
            self.phase = "complete"
            self.close()

    def payload(self) -> dict[str, object]:
        all_gaps = self.import_gaps_us + self.backup_gaps_us
        exact = self.import_index == REQUIRED_RUNS and self.backup_index == REQUIRED_RUNS
        longest = max(all_gaps)
        return {
            "schema_version": 1,
            "evidence_kind": "final_benchmark_raw" if exact else "instrumentation_probe_not_final_benchmark",
            "workload": "heartbeat",
            "title": "Real Tk import and backup heartbeat",
            "seed": SEED,
            "dataset": dataset_metadata(self.data_dir),
            "environment": environment(),
            "command": [sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]],
            "heartbeat_interval_ms": HEARTBEAT_MS,
            "import_run_count": self.import_index,
            "backup_run_count": self.backup_index,
            "required_runs_each": REQUIRED_RUNS,
            "import_durations_us": self.import_durations_us,
            "backup_durations_us": self.backup_durations_us,
            "raw_import_heartbeat_gaps_us": self.import_gaps_us,
            "raw_backup_heartbeat_gaps_us": self.backup_gaps_us,
            "import_heartbeat_stages": self.import_stages,
            "backup_heartbeat_stages": self.backup_stages,
            "import_heartbeat_statistics": statistics(self.import_gaps_us),
            "backup_heartbeat_statistics": statistics(self.backup_gaps_us),
            "combined_heartbeat_statistics": statistics(all_gaps),
            "longest_tk_freeze_us": longest,
            "target_ms": 100,
            "target_statistic": "max",
            "pass": exact and longest < FREEZE_TARGET_US,
            "process_exit_code": 0,
        }


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path(".runtime/benchmark"))
    parser.add_argument("--runs", type=int, default=REQUIRED_RUNS)
    parser.add_argument("--output", type=Path)
    options = parser.parse_args(arguments)
    if not 1 <= options.runs <= REQUIRED_RUNS:
        raise ValueError("runs must be between 1 and 10")
    require_dataset(options.data_dir)
    benchmark = WindowBenchmark(options.data_dir, options.runs)
    messages: list[str] = []

    def open_file(**_kwargs: object) -> str:
        return str(options.data_dir / "import-5000.csv")

    def save_file(**_kwargs: object) -> str:
        return str(benchmark.backup_path)

    def info(_title: str, message: str, **_kwargs: object) -> None:
        messages.append(message)

    with (
        patch("tkinter.filedialog.askopenfilename", side_effect=open_file),
        patch("tkinter.filedialog.asksaveasfilename", side_effect=save_file),
        patch("tkinter.messagebox.showinfo", side_effect=info),
        patch("tkinter.messagebox.showerror", side_effect=lambda _title, text, **_kwargs: benchmark.fail(text)),
    ):
        benchmark.root.mainloop()
    if benchmark.failures:
        raise RuntimeError("; ".join(benchmark.failures))
    database = Database(benchmark.ledger_path)
    database.open()
    try:
        problems = database.book_check()
        if problems:
            raise RuntimeError(f"Final real-Tk book check failed: {len(problems)} problems")
    finally:
        database.close()
    payload = benchmark.payload()
    payload["final_book_check"] = "PASS"
    payload["completion_messages"] = messages
    output = options.output or options.data_dir / "raw" / "heartbeat.json"
    write_json(output, payload)
    stats = payload["combined_heartbeat_statistics"]
    print(
        f"heartbeat exit=0 imports={benchmark.import_index} backups={benchmark.backup_index} "
        f"p50={stats['p50_us'] / 1000:.3f}ms p95={stats['p95_us'] / 1000:.3f}ms "
        f"p99={stats['p99_us'] / 1000:.3f}ms max={stats['max_us'] / 1000:.3f}ms pass={payload['pass']}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
