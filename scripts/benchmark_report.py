"""Render BENCHMARK.md exclusively from completed raw benchmark JSON."""
# ruff: noqa: E402 -- direct script execution needs the repository root on sys.path.

from __future__ import annotations

import argparse
import json
import shlex
import sys
import tkinter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.benchmark_common import TARGETS


def milliseconds(microseconds: int | float) -> str:
    return f"{microseconds / 1000:.3f}"


def command_text(command: list[str]) -> str:
    return " ".join(shlex.quote(part) for part in command)


def observation_block(observations: list[int]) -> str:
    lines = []
    for start in range(0, len(observations), 8):
        lines.append(", ".join(str(value) for value in observations[start : start + 8]))
    return "\n".join(lines)


def result_row(name: str, result: dict[str, Any]) -> str:
    stats = result["statistics"]
    return (
        f"| {result['title']} | {result['sample_count']} | {milliseconds(stats['p50_us'])} | "
        f"{milliseconds(stats['p95_us'])} | {milliseconds(stats['p99_us'])} | {milliseconds(stats['max_us'])} | "
        f"{result['target_statistic']} < {result['target_ms']} | {'PASS' if result['pass'] else 'FAIL'} | "
        f"{result['process_exit_code']} |"
    )


def build(data_dir: Path, chain_exit: int) -> str:
    collection = json.loads((data_dir / "benchmark-results.json").read_text(encoding="utf-8"))
    results: dict[str, dict[str, Any]] = collection["results"]
    missing = [name for name in (*TARGETS, "heartbeat") if name not in results]
    if missing:
        raise RuntimeError(f"Missing final workloads: {', '.join(missing)}")
    for name in TARGETS:
        result = results[name]
        if result["evidence_kind"] != "final_benchmark_raw" or result["sample_count"] != TARGETS[name]["samples"]:
            raise RuntimeError(f"{name} does not contain its exact final sample count")
    heartbeat = results["heartbeat"]
    if (
        heartbeat["evidence_kind"] != "final_benchmark_raw"
        or heartbeat["import_run_count"] != 10
        or heartbeat["backup_run_count"] != 10
    ):
        raise RuntimeError("Heartbeat evidence does not contain 10 import and 10 backup runs")

    dataset = collection["dataset"]
    environment = collection["environment"]
    lines = [
        "# Populated-ledger benchmark evidence",
        "",
        "**Scope:** measured benchmark slice on base commit `d04520c` plus the uncommitted working-tree changes "
        "described below. This is not a release commit, independent review, release sign-off, power-loss-durability "
        "claim, accessibility sign-off, or macOS verification.",
        "",
        "## Method and workload",
        "",
        f"- Recorded at UTC: `{environment['recorded_at_utc']}`; final resumed workload-chain process exit code: "
        f"**{chain_exit}**. The two earlier harness-validation stops each exited **1**, as explained below.",
        f"- Seed: `{dataset['seed']}`. Exact generated population: **{dataset['entries']:,} entries** and "
        f"**{dataset['splits']:,} splits**, {dataset['own_accounts']} own accounts, "
        f"{dataset['expense_categories_with_ten_year_budgets']} budgeted expense categories and "
        f"{dataset['years']} years / 120 monthly budget rows per category.",
        f"- Dates span 2016–2025; measured month `{dataset['month']}`. The import statement has "
        f"{dataset['import_rows']:,} rows, of which {dataset['preloaded_import_rows']:,} were preloaded; each "
        "5,000-row sample starts from a fresh copy of the same baseline. Import-one and save samples remove their "
        "added entry outside the timed region. Backup includes snapshot, encryption, disk flush, read-back decrypt "
        "and full checked comparison. Restore includes decrypt, full validation and restore.",
        "- Register measures the service page of 200 rows with exact running balances; budget measures all category "
        "rows and rollover; report includes both Agg chart PNGs. Startup measures the child process from launch "
        "through `SMOKE_OK`, which polls until both the ledger and Agg register chart are actually usable.",
        "- Real-Tk heartbeat drives the production file/profile/preview/commit import workflow and production "
        "password/snapshot/encrypt/check backup workflow. Dialogs are mocked only to prevent modal blocking; possible "
        "matches choose Add. Ten baseline restores use explicit completion callbacks and are outside heartbeat "
        "recording. A final full book check must pass.",
        "- Percentiles use **nearest rank**: sort the n observations ascending and select 1-based rank "
        "`ceil(percentile × n / 100)`. Raw values and statistics are integer microseconds; tables display "
        "milliseconds. PASS requires the exact sample count and strict `<` target comparison. A completed miss "
        "remains FAIL and exits successfully so evidence can be collected; measurement errors remain failures.",
        "",
        "## Hardware, OS and runtime",
        "",
        "| Field | Observed value |",
        "|---|---|",
        f"| Base commit / tree | `{environment['repository_commit']}` / {environment['working_tree']} |",
        f"| Platform | `{environment['platform']}` |",
        f"| Machine | `{environment['machine']}` |",
        f"| Processor | `{environment['processor']}` |",
        f"| Logical CPUs | {environment['logical_cpu_count']} |",
        f"| Physical memory | {environment['physical_memory_bytes']:,} bytes |",
        f"| CPython | `{environment['python']}` |",
        f"| SQLite | `{environment['sqlite']}` |",
        f"| Tcl/Tk (same runtime, report probe) | `{tkinter.Tcl().eval('info patchlevel')}` |",
        f"| PyNaCl | `{environment['pynacl']}` |",
        f"| matplotlib | `{environment['matplotlib']}` |",
        f"| Dataset generation seconds | {dataset['generation_seconds']:.3f} |",
        f"| Import CSV SHA-256 | `{dataset['import_sha256']}` |",
        "",
        "## Target summary",
        "",
        "All service times below are milliseconds. Max is included for every workload, although only heartbeat "
        "uses max as its target statistic.",
        "",
        "| Workload | n | p50 ms | p95 ms | p99 ms | max ms | Target | Result | Process exit |",
        "|---|---:|---:|---:|---:|---:|---|---|---:|",
    ]
    lines.extend(result_row(name, results[name]) for name in TARGETS)
    combined = heartbeat["combined_heartbeat_statistics"]
    import_stats = heartbeat["import_heartbeat_statistics"]
    backup_stats = heartbeat["backup_heartbeat_statistics"]
    lines.extend(
        [
            "",
            "### Real-Tk heartbeat (20 ms scheduled interval)",
            "",
            "| Path | Runs | p50 gap ms | p95 gap ms | p99 gap ms | Longest gap ms | Result | Process exit |",
            "|---|---:|---:|---:|---:|---:|---|---:|",
            f"| Import | {heartbeat['import_run_count']} | {milliseconds(import_stats['p50_us'])} | "
            f"{milliseconds(import_stats['p95_us'])} | {milliseconds(import_stats['p99_us'])} | "
            f"{milliseconds(import_stats['max_us'])} | — | — |",
            f"| Backup | {heartbeat['backup_run_count']} | {milliseconds(backup_stats['p50_us'])} | "
            f"{milliseconds(backup_stats['p95_us'])} | {milliseconds(backup_stats['p99_us'])} | "
            f"{milliseconds(backup_stats['max_us'])} | — | — |",
            f"| Combined / freeze target | 20 | {milliseconds(combined['p50_us'])} | "
            f"{milliseconds(combined['p95_us'])} | {milliseconds(combined['p99_us'])} | "
            f"{milliseconds(combined['max_us'])} | {'PASS' if heartbeat['pass'] else 'FAIL'} | "
            f"{heartbeat['process_exit_code']} |",
            "",
            f"Final real-Tk full book check: **{heartbeat['final_book_check']}**. Longest observed Tk heartbeat "
            f"gap: **{milliseconds(heartbeat['longest_tk_freeze_us'])} ms**; target strictly `< 100 ms`. "
            "Import and backup heartbeat percentiles are reported separately above, as required.",
            "",
            "## Explanations and remediation",
            "",
            "- Register originally used a correlated running-balance aggregate per displayed row. It now computes "
            "one windowed balance over the account's ordered splits, with same-transaction splits treated as peers, "
            "then applies the page limit. Exact page-two and same-transaction regression tests preserve behavior.",
            "- Budget originally queried category spending once per category per elapsed month. It now loads budget "
            "rows and the whole required category/month spending range in bulk, then calls the unchanged rollover "
            "formula. The same bulk spending map also preserves current spending for unbudgeted categories. No index "
            "or schema text changed, preserving exact version-1 backup schema validation.",
            "- Existing-ledger startup now uses `PRAGMA quick_check` plus `PRAGMA foreign_key_check`; new ledgers "
            "retain the full per-entry book check, and backup/restore/crash validation paths are unchanged. Smoke "
            "mode polls actual ledger/Agg readiness instead of always waiting three seconds.",
            "- The first exact 10+10 heartbeat set failed on two import gaps, with longest gap 112.119 ms; backup "
            "passed at 34.713 ms. Batched preview rendering was then tested at 100 rows and finally 25 rows, with "
            "Import disabled until every row is present. The 100-row rerun still had one 115.117 ms import gap. "
            "Both FAIL JSON files are retained and reproduced below; the final heartbeat section uses the exact "
            "25-row rerun. No target was relaxed.",
            "- Harness correction: the first full chain stopped before producing one-row final evidence because "
            "shorter probe imports had intentionally left durable import observations behind after their test "
            "transactions were deleted. The one-row workload now copies the source ledger once per invocation, "
            "removes only earlier synthetic `One row …` observations and links inside that disposable copy outside "
            "the timed samples, then removes the work copy. The source ledger is unchanged. This preserves the "
            "application's deliberate deleted-import history; the stopped runs were measurement errors, not target "
            "misses or app changes.",
        ]
    )
    misses = [name for name in TARGETS if not results[name]["pass"]]
    if not heartbeat["pass"]:
        misses.append("heartbeat")
    if misses:
        lines.append("- **Unwaived target misses:** " + ", ".join(misses) + ".")
        for name in misses:
            lines.append(
                f"  - `{name}`: retain FAIL; profile the raw outliers on the benchmark machine, add a failing "
                "correctness/performance regression before any further fix, and rerun the full exact sample count. "
                "Do not relax the target or substitute a shorter probe."
            )
    else:
        lines.append(
            "- No target miss remains in this measurement set. Retain the new regression tests and rerun every "
            "target at an actual release commit; this working-tree result is not release sign-off."
        )
    lines.extend(["", "## Exact commands, exits and every raw observation", ""])

    for name in TARGETS:
        result = results[name]
        stats = result["statistics"]
        lines.extend(
            [
                f"### {name}: {result['title']}",
                "",
                f"Command: `{command_text(result['command'])}`",
                "",
                f"Process exit `{result['process_exit_code']}`; n={result['sample_count']}; "
                f"p50={stats['p50_us']} µs; p95={stats['p95_us']} µs; p99={stats['p99_us']} µs; "
                f"max={stats['max_us']} µs; result={'PASS' if result['pass'] else 'FAIL'}.",
                "",
            ]
        )
        if "child_exit_codes" in result:
            lines.extend(
                [
                    "Child exit codes, in observation order:",
                    "",
                    "```text",
                    observation_block(result["child_exit_codes"]),
                    "```",
                    "",
                ]
            )
        lines.extend(
            [
                "Raw observations in execution order (integer microseconds):",
                "",
                "```text",
                observation_block(result["raw_observations_us"]),
                "```",
                "",
            ]
        )

    lines.extend(
        [
            "### heartbeat: real Tk import and backup",
            "",
            f"Command: `{command_text(heartbeat['command'])}`",
            "",
            f"Process exit `{heartbeat['process_exit_code']}`; imports={heartbeat['import_run_count']}; "
            f"backups={heartbeat['backup_run_count']}; result={'PASS' if heartbeat['pass'] else 'FAIL'}; "
            f"final book check={heartbeat['final_book_check']}.",
            "",
            "Import run durations in execution order (integer microseconds):",
            "",
            "```text",
            observation_block(heartbeat["import_durations_us"]),
            "```",
            "",
            "Backup run durations in execution order (integer microseconds):",
            "",
            "```text",
            observation_block(heartbeat["backup_durations_us"]),
            "```",
            "",
            "Every import heartbeat gap in observation order (integer microseconds):",
            "",
            "```text",
            observation_block(heartbeat["raw_import_heartbeat_gaps_us"]),
            "```",
            "",
            "Every backup heartbeat gap in observation order (integer microseconds):",
            "",
            "```text",
            observation_block(heartbeat["raw_backup_heartbeat_gaps_us"]),
            "```",
            "",
            "The earlier `.runtime/report-probe.json` (3,000 entries, 3 samples) and `.runtime/benchmark/probes/` "
            "are instrumentation only. They are not used as final evidence for any target above.",
            "",
        ]
    )
    for label, filename in (
        ("synchronous preview", "heartbeat-full-before.json"),
        ("100-row preview batches", "heartbeat-batched100-before.json"),
    ):
        path = data_dir / "probes" / filename
        if not path.exists():
            continue
        earlier = json.loads(path.read_text(encoding="utf-8"))
        lines.extend(
            [
                f"## Superseded heartbeat remediation run: {label}",
                "",
                f"Result={'PASS' if earlier['pass'] else 'FAIL'}; process exit "
                f"{earlier['process_exit_code']}; imports={earlier['import_run_count']}; "
                f"backups={earlier['backup_run_count']}; longest gap="
                f"{earlier['longest_tk_freeze_us']} µs. This complete run is retained as remediation evidence, "
                "not substituted for the final result above.",
                "",
                "Import durations (integer microseconds):",
                "",
                "```text",
                observation_block(earlier["import_durations_us"]),
                "```",
                "",
                "Backup durations (integer microseconds):",
                "",
                "```text",
                observation_block(earlier["backup_durations_us"]),
                "```",
                "",
                "Every import heartbeat gap (integer microseconds):",
                "",
                "```text",
                observation_block(earlier["raw_import_heartbeat_gaps_us"]),
                "```",
                "",
                "Every backup heartbeat gap (integer microseconds):",
                "",
                "```text",
                observation_block(earlier["raw_backup_heartbeat_gaps_us"]),
                "```",
                "",
            ]
        )
    return "\n".join(lines)


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path(".runtime/benchmark"))
    parser.add_argument("--chain-exit", type=int, required=True)
    parser.add_argument("--output", type=Path, default=Path("BENCHMARK.md"))
    options = parser.parse_args(arguments)
    options.output.write_text(build(options.data_dir, options.chain_exit), encoding="utf-8")
    print(options.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
