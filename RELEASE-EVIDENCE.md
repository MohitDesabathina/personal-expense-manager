# Personal Expense Manager — release evidence matrix

**BLOCKED on performance, 29 December 2026.** Round 3 passed 136 Windows tests. See STATUS.md for the frozen candidate, exact hashes, commands, and failing timings. No independent audit.

The preceding candidate (round 2) is `release-check/02 café r2/app` under the task workspace. Use its sibling `gate-before.json` and `gate-after.json` to identify all 184 files. Their SHA-256 is `00f86d231ae74a847d4cf363f59e8f8acf3f3d3bba614a383198932c53578a93`. The evidence update itself postdates the snapshot. See STATUS.md for command exits, timings and archive digest. No commit created.

This matrix maps every approved requirement to implemented tests and retained evidence. A working-tree PASS is not represented as clean-release or independent sign-off. macOS application runs are NOT RUN, and power-loss durability is not claimed.

## R1–R15 traceability

| Requirement | Actual tests and evidence | Working-tree result | Round 3 clean-tree result |
|---|---|---|---|
| **R1 — exact minor-unit money** | `tests/test_money.py`: 0/2/3-decimal currencies, 10,000 seeded round trips, malformed/excess decimal refusal, and forbidden `float(`/`REAL`/`round(` source scan. `tests/test_currency.py` covers user-facing precision. Logs: `.runtime/verify-fast-product-package.log`, `.runtime/product-slice-focused.log`. | PASS | PASS · full.log |
| **R2 — SQLite split invariant** | `tests/test_invariants.py`: raw-SQL missing, single, unbalanced, changed, deleted, and moved splits; dropped-trigger book-check control. Database pragmas and book checks are exercised through the ledger, backup, smoke, and crash suites. | PASS | PASS · full.log |
| **R3 — distinguishable named rows** | `tests/test_rows.py`: identical purchases retain transaction identity/messages across register, import preview, accounts/categories, recurring/due, budget, and report rows. `tests/test_ledger_core.py` covers stable register identities and origins. Log: `.runtime/product-slice-focused.log`. | PASS | PASS · full.log |
| **R4 — exactly-once named write feedback** | `tests/test_feedback.py`: write-action/message matrix, post-commit worker response, exactly-once UI dispatch, named file actions, pending guards, and recurring-skip feedback. Log: `.runtime/product-slice-focused.log`. | PASS | PASS · full.log |
| **R5 — durable import decisions** | `tests/test_import.py`: D1–D14 for same/overlapping files, genuine duplicates, referenced revisions, Add/Link/Leave out, forced re-add, deleted links, revision orders, and idempotent reimport. `tests/test_import_ui.py` covers real Tk review. | PASS | PASS · full.log |
| **R6 — atomic import and row diagnostics** | `tests/test_import.py`: malformed rows, strict encoding, line/column/reason, explicit unreadable-row leave-out, external lock and injected mid-write rollback. K2/K3 process-kill evidence is retained separately. | PASS | PASS · full.log |
| **R7 — anchored idempotent recurrence** | `tests/test_recurrence.py`: anchor days 28–31 over 48 months, leap/year-2100, UTC+14/UTC-11, clock reversal, restart, deletion, and post/skip history. `tests/test_planning_ui.py` covers real Tk planning. | PASS | PASS · full.log |
| **R8 — exact rollover and tombstones** | `tests/test_rollover.py`: NONE/SURPLUS/ALL worked values, 1,000 seeded closed-form comparisons, zero versus NULL, temporary budgets, gaps, restart, and rollback. | PASS | PASS · full.log |
| **R9 — confirmed-write/process-kill durability** | `tests/test_crash.py`, `test_import_crash.py`, `test_backup_crash.py`: K1–K5. Logs: `.runtime/k1-evidence.log` through `k5-evidence.log`; 50 K1 kills, hot-journal K2, post-commit K3, all-old/all-new K4, and K5 journal-off control. Process kills only, not power loss. | PASS | PASS · full.log |
| **R10 — authenticated backup and safe restore** | `tests/test_backup.py`: header/KDF/stream parameters, every header byte/frame, drop/swap/repeat/append/truncate/FINAL, hostile bounds, in-memory validation, rollback, and restart fidelity. `tests/test_backup_ui.py` covers real Tk. | PASS | PASS · full.log |
| **R11 — exact monthly identity** | `tests/test_report.py`: 200 seeded ledgers, openings, boundaries, transfers, refunds, equity, archived/system accounts, empty months, 0/2/3 decimals, and escaped offline HTML. `tests/test_report_ui.py` covers charts/export. | PASS | PASS · full.log |
| **R12 — private data absent from logs/artifacts** | `tests/test_lock_logging.py` and workflow suites: 34 successful actions and 26 induced failures with private sentinels/paths; passwords checked in HTML, encrypted backups, and safe errors. Log: `.runtime/hardening-focused-final.log`. | PASS | PASS · full.log |
| **R13 — responsiveness and bounded waits** | `tests/test_timeouts.py`: deterministic stalled CSV/backup reads/writes, 30-second no-progress semantics with injected short deadlines, child kill/join, same-worker recovery, cleanup, safe errors, and pending-control restoration. `BENCHMARK.md`: real-Tk 10 import + 10 backup heartbeat runs; post-hardening maximum 87.076 ms. | PASS with stated workload/platform limits | Timeout tests passed. Maximum gap 730.955 ms, FAIL |
| **R14 — keyboard, contrast, and scaling** | `tests/test_accessibility.py`, `test_theme.py`, `test_ui_core.py`: real Tk key events, Tab/Return/Escape, mnemonics/accelerators, focus contrast, dynamic style states, long content, and all six tabs at 1280×720 at 100%/150%/200%. Screenshots: `docs/screenshot-light.png` and `docs/screenshot-dark.png`. Windows-only; no screen-reader certification. | PASS with stated limits | PASS on Windows · full.log and inspected screenshots |
| **R15 — restart persistence and no network** | `tests/test_smoke.py` and `tests/test_offline_e2e.py`: sockets blocked; typed entry, import/reimport, budget, recurring post/skip, charted HTML report, encrypted backup/restore, safety copy, book checks, and restart. Fresh `.venv` and copied path with spaces/non-ASCII characters. Logs: `.runtime/offline-e2e-focused.log`, `.runtime/offline-e2e-final-package.log`. | PASS | PASS · full.log |

The latest aggregate working-tree gate passed **133 tests**: 84 fast tests with 30,345 subtests and 49 full-only tests. The final clean gate must confirm or supersede these totals; see `STATUS.md` for the latest recorded counts rather than treating this working-tree snapshot as clean-release evidence.

## Final gate

The round 3 clean source in release-check/02 café r3/app passed fresh online and offline setup, package and restart checks. The 136-test full run exited 0. Three failures block release. Fast took 60.619 seconds, startup p95 was 5401.817 ms and maximum heartbeat gap was 730.955 ms. The independent gate remains outstanding. The exact frozen package predates this report.

## Release gate for round 2

| Gate item | Evidence currently present | Final status |
|---|---|---|
| Online and offline setup | Separate fresh environments, 27 verified downloads, 114.383 and 117.205 seconds | PASS |
| Fast and full | 85 fast tests, 135 full, exit 0. Fast took 84.961 seconds | Functional PASS, timing FAIL |
| Copied path and offline workflow | Rebuilt in a Unicode path with spaces. Isolated offline ZIP workflow and persistence passed | PASS |
| R1–R15 | See matrix and round 2 gate logs | R13 missed |
| Performance | Register p95 120.507 ms, startup p95 3013.727 ms, longest import pause 277.247 ms | FAIL |
| Dependency audits | `SECURITY-AUDIT.md` and `audits/`: 26 exact pins queried per target; one Pillow 13.0.0 advisory retained per target | PASS as executed OSV queries; not a no-vulnerability guarantee |
| Documentation and notices | README, real light/dark screenshots, feature comparison, support matrix, `THIRD-PARTY-NOTICES.md`, and `licenses/` | Screenshots inspected, release review pending |
| Independent FAANG-rubric review | Not yet performed on the exact final tree | PENDING |
| Portfolio and harness lessons | App 02 is `verifying`; no completion entry yet | PENDING |

## Platform truth table

| Check | Windows x64 | Intel macOS | Apple Silicon macOS |
|---|---|---|---|
| Runtime probe | PASS: CPython 3.14.11 / SQLite 3.55.0 / Tk 9.0.4 | NOT RUN | NOT RUN |
| Complete lockfile and artifact hashes | PASS | PASS: downloaded wheels hash/tag checked | PASS: downloaded wheels hash/tag checked |
| OSV exact-pin audit | EXECUTED: 26 pins, one Pillow finding | EXECUTED: 26 pins, one Pillow finding | EXECUTED: 26 pins, one Pillow finding |
| Application verification | Clean functional PASS, performance pending | NOT RUN | NOT RUN |
| Power-loss durability | NOT RUN / not claimed | NOT RUN / not claimed | NOT RUN / not claimed |

No skipped display or runtime check is presented as a pass. No final release claim is made by this matrix.
