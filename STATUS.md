# Development notes

GitHub records December 30, 2026 (UTC) as the creation date of this repository. Earlier commit dates include reconstructed milestones and cannot establish the original development timeline. For example, the [version of SPEC.md recorded on 2017-01-09](https://github.com/MohitDesabathina/personal-expense-manager/blob/9886f37c399917ba131e79b60bb651dc81813182/SPEC.md) contains a reference to 2026-12-27.

An [earlier edit](https://github.com/MohitDesabathina/personal-expense-manager/commit/8d0712382e96d5fb12065e76d02af7eec4ee93b8) removed the portfolio approval and version-check dates from the specification. Those dates refer to the portfolio review. The Kimi workspace paths in the log refer to a local environment.

OpenAI Codex assisted with documentation and CI configuration. See the [workflow](.github/workflows/ci.yml) for the checks it runs and [GitHub Actions](https://github.com/MohitDesabathina/personal-expense-manager/actions/workflows/ci.yml) for results by commit. The [benchmark notes](BENCHMARK.md) describe the available measurements.

## Historical log

The entries below retain the original build notes. Pending tasks, local paths and packaging results reflect those runs. Some referenced files are outside this repository. Follow the [README](README.md) for current instructions.

# Status — Personal Expense Manager

## 29 December 2026 · final Windows candidate, round 3 of 3

**BLOCKED.** Three timing requirements failed. No fourth repair or independent audit. Do not mark done. The frozen copy is `release-check/02 café r3/app` under the task workspace. Preserve this directory. Commands below use its working directory unless indicated. JSON files beside app/ contain exact arguments, seconds and process exit. Log files share those names. To reproduce timings use a fresh copy of the synthetic 100,000-entry fixture and a new output directory.

| Check | Command | Exit, wall time | Observed result |
|---|---|---|---|
| Clean online | online/ cmd /d /c setup.bat | 0, 72.184 s | 27/27 SHA-256 values matched artifact-hashes.json |
| Clean offline | cmd /d /c setup.bat offline | 0, 58.714 s | Fresh runtime and venv, Tk/Agg smoke passed |
| Fast | cmd /d /c verify.bat fast | 0, 60.619 s | **FAIL timing**, under 60 s required. Ruff, mypy and 86 tests plus 30,345 subtests passed |
| Full | cmd /d /c verify.bat full | 0, 309.064 s | 86 fast and 50 full-only tests, 136 total. Full-only phase uses double quiet, 50 pass dots, no skip markers |
| Register | .venv/Scripts/python.exe scripts/benchmark.py run register --data-dir ../bench --output ../register-raw.json | 0, 5.385 s | PASS p95 57.670 ms, n=100 |
| Heartbeat | .venv/Scripts/python.exe scripts/benchmark_window.py --data-dir ../bench --output ../window-raw.json | 0, 120.793 s | **FAIL**, max 730.955 ms vs under 100 ms, 10 imports + 10 backups, final book check passed |
| Startup | .venv/Scripts/python.exe scripts/benchmark.py run startup --data-dir ../bench --output ../startup-raw.json | 0, 269.431 s | **FAIL**, p95 5401.817 ms vs under 3000 ms, 100/100 smoke launches exited 0 |

All 184 working-tree hashes matched before and after verification and again after measurements. SHA-256 of gate-before.json is `ef704496820a8d6f5b29c67e8ec1c2cac25ac3ce0e7ee265a051233d1c0a015d`. The deterministic ZIP at app/dist/personal-expense-manager.zip contains 183 matching payloads, omitting .gitignore. SHA-256 `e1dd9fd43e21e3eeacc6a43a4f92c5a16478551ca974030588ea6c4a6628e21b`. These hashes describe the frozen copy. Status, benchmark, matrix and README reporting updates postdate it.

Full verification covers offline ZIP rebuild with no inherited site packages, socket blocking, restart, real Tk checks, K1–K5 process interruption and failure modes. Mac not runtime-verified. No power-loss proof. Three OSV results retain the same Pillow advisory. No independent PASS. Remaining ten performance workloads were not repeated on this failed candidate. The next active checkpoint is App 03.

## 29 December 2026 · last correction round preparation

Round 2 window-raw.json measured 10 imports and 10 backups. Six import heartbeat gaps exceeded 100 ms, max 277.247 ms. Backup max was 84.182 ms. startup-raw.json records 100 launches, p95 3013.727 ms. Both commands exited 0 but missed their targets. post-benchmark.json matches the frozen source. Clean functional results below apply to round 2 only.

The additional collision-heavy CSV test in tests/test_import.py failed before the change, 1,640 fingerprints instead of 40. See release-check/02 café r2/fingerprint-red.log. Index keys and statement dates once, limit each Tk preview batch by time as well as count and avoid a redundant chart layout pass. The focused pytest command on tests/test_import.py tests/test_import_ui.py tests/test_ui_core.py passed 30 tests in 21.34 s (exit 0, focused.log). The idle polling check then narrowed to the selected register. Next run the final gates under release-check/02 café r3.

## 29 December 2026 · round 2 clean Windows gate

Frozen candidate under workspace `release-check/02 café r2/app`. The source manifest SHA-256 is `00f86d231ae74a847d4cf363f59e8f8acf3f3d3bba614a383198932c53578a93`. Both gate manifests match all 184 working-tree files, including non-ignored untracked files. The 183-member ZIP at `app/dist/personal-expense-manager.zip` omits only .gitignore. SHA-256 `e0dded2ef5c5e1b8857da20df887194b47ca4e7bf1e9529e1edc8ed9f7cbc038`. Evidence records written after verification are outside that frozen snapshot.

| Check from the indicated clean directory | Exit | Seconds | Evidence beside app/ |
|---|---|---|---|
| online/ cmd /d /c setup.bat | 0 | 114.383 | online.log, online.json, artifact-hashes.json, 27/27 matched |
| app/ cmd /d /c setup.bat offline | 0 | 117.205 | offline.log and offline.json, new runtime and environment using only the validated cache |
| app/ cmd /d /c verify.bat fast | 0 | 84.961 | fast.log, 85 tests + 30,345 subtests. **Timing FAIL**, required under 60 s |
| app/ cmd /d /c verify.bat full | 0 | 488.301 | full.log, 85 fast + 50 full-only tests (50 dots at 100%, no failures/skips), 135 total. The standalone fast invocation is not added again |
| release.py inspection | 0 | included in driver | gate-before.json, gate-after.json, verified-bytes.json. Compared every ZIP payload to source |
| app/ scripts/benchmark.py run register | 0 | see register.json | register-raw.json, n=100 p50 85.613 ms, p95 120.507 ms, p99 135.124 ms, max 143.017 ms. PASS |

Full tests include an isolated, socket-blocked ZIP workflow and restart, shell fixtures, accessibility, SQLite failures, transaction boundaries and process interruption. K1 recorded 50 confirmed writes and 50 clean relaunches. K1–K5 logs are in app/.runtime. No claim of power-loss testing. Mac not runtime-verified.

All three OSV refresh commands exited 0, querying 26 public pins each. See osv-*.json command records and *-osv.json raw responses. Pillow 13.0.0 still matches GHSA-rr9w-vmjp-9cg9. Preserve this finding. The action list and exact arguments for every driver execution are in the corresponding JSON beside each log.

Next finish heartbeat and startup measurement, evaluate timing gaps, and reconcile final evidence before external review. No audit PASS or release sign-off.

## 2026-12-29 · release round 2 candidate

Round 1 evidence is in release-check/02 café r1, relative to the Kimi task root. JSON files retain exact argument lists, exit codes and elapsed seconds. Matching logs retain the console output.
- verify.bat fast exited 0 in 52.131 s, 85 passed and 30,345 subtests. verify.bat full exited 1 in 255.677 s with one failed launcher test (test_startup.py:127 could not find Bash). Packaged smoke, deterministic source ZIP and socket-blocked end-to-end tests passed in that invocation. gate-before.json and gate-after.json matched for all 183 files. ZIP 182 members matched source except .gitignore. This failed snapshot is superseded.
- Unified shell discovery using the POSIX sh that the launcher declares. shell exited 0, 11 setup/startup tests in 16.373 s. Simulated Mac only. Corrected eager CSV formatting after lazy-red failed, then lazy-green exited 0 with two tests in 9.638 s. The 10+10 real Tk benchmark still missed its 100 ms maximum at 169.187 ms (window-raw.json, process 0). Reduced repeated date conversions afterward.
- Moved Agg loading alongside database validation. The first focused check exposed a Tk finalizer outside the main thread. Collect retired windows before starting the ledger worker. startup-tests2 with warnings as errors exited 0, 15 tests in 33.725 s. Three diagnostic startup batches of 5, 8 and 10 launches respectively had p95 of 5169.838, 3422.127 and 3938.223 ms. They do not establish release performance.
- Reopened ledgers used two decimals even for JPY and KWD. currency-red reproduced 12300 instead of 123 and a rejected 1.234. The ledger worker now supplies actual book precision with account results, ahead of planning responses. currency-green ran the UI core, planning and backup suites with warnings as errors, exit 0, seven passed in 88.728 s. lint3 and types3 exited 0.
- Next use release-check/02 café r2 for clean setup, exact source manifests, verification, package inspection and measured targets. Keep verifying pending performance and independent review. No macOS runtime claim.

## 2026-12-29 · clean verification corrections, round 1

The previous clean export failed one setup test and three performance targets. The current SPEC references existing test files. The setup fixture now generates hash-checked synthetic wheels in its temporary project. Windows finds Git's sh even when only git.exe is on PATH. Setup imports the built-in hash module. The packaged offline test now builds a fully isolated venv. No production lock changed.

The register computes balances on a sorted prefix including up to 99 trailing peers allowed by the schema. Tk uses the selected row to resolve the entry, avoiding duplicate widget IDs. Accounts now scroll and fit whole rows. Real 1280×720 screenshots recaptured and inspected in both themes. Selected tab, read-only asset picker and last complete row are legible.

Evidence under workspace release-check/02 café r1. Each label below has .json with command, wall duration and exit, and .log with output. The first copy included 183 working-tree files, including untracked sources. Corrections followed export, so before.json identifies the initial copy only.

- setup.bat offline failed (setup, exit 1, 0.654 s, missing Get-FileHash in inherited module path). Process-only PSModulePath retry setup2 exited 0 in 70.329 s. Verify the launcher fix in the next empty export.
- focused exited 1 in 22.474 s, 16 passed and six missing-sh failures. focused2 ran pytest on setup scripts, accessibility, db, boundaries, theme and ledger core using the copied interpreter. Exit 0, 28 passed in 15.798 s.
- rows-red reproduced TclError Item 37 already exists at all three scales, exit 1. rows-green exited 0 in 6.737 s with 10 tests and six subtests passing.
- scripts/benchmark.py run register on 100,000 synthetic entries, n=100, exit 0 in 4.769 s. p50 34.940 ms, p95 46.020, p99 70.175, max 73.760. Raw bench/raw/register.json.
- viewport exited 0 in 9.124 s with eight tests and 12 subtests passing. recapture exited 0 in 3.523 s. Initial Ruff exit 1 on E501 and B023 in new tests, corrected before the gate.
- Next run fast/full and packaged offline checks, remeasure startup and heartbeat, then freeze an exact clean candidate. No independent audit or Mac runtime result yet.

## Implemented

### Ledger core
- Exact minor-unit parsing/formatting for 0, 2 and 3 decimal currencies; grouped and Indian-grouped input; excessive decimals and malformed groups are refused.
- STRICT SQLite schema, rollback journal with `synchronous=EXTRA`, and commit-time balanced-split enforcement using the deferred-key design.
- General balanced entries and transfers with 2–100 splits, entry edit/delete, named post-commit feedback, account/category add, rename, archive/restore and safeguarded delete.
- Paged registers with stable entry identities, running balances and origins. Launchable Tk UI, dedicated ledger thread, pending-write guards, sample ledger and Agg chart.
- Empty-file OS single-instance lock, metadata-only rotating action logs, light/dark palettes, keyboard bindings and 100%/150%/200% scaling checks.
- Keyboard evidence exercises account Return, Tab traversal, dialog Return/Escape, menu mnemonics and Ctrl+I/Ctrl+R/Ctrl+B/Ctrl+Q/Ctrl+D. Real-Tk layout checks cover all six tabs at 1280×720 and 100%/150%/200%, long unbroken content, button reachability and focus contrast; transient status text is elided while full errors remain in dialogs. Real widget state checks cover selected/active Notebook tabs, readonly/focused/disabled Comboboxes, selection and arrow colors, and related button/check/radio states in both themes.
- Existing ledgers pass application/version, `quick_check` and foreign-key validation before any schema or transaction write. Required SQLite settings are read back, including `fullfsync=ON` on macOS. Busy, capacity and read-only failures roll back with safe messages and recover; damaged files stay byte-identical and a real-Tk workflow restores a checked encrypted backup into a new ledger file.
- Source/AST checks confine explicit transaction control to `db.tx`, keep `ui` free of `repo`/`sqlite3`, and keep Tk out of background workers. A real-Tk/worker test also proves callbacks stay on the main thread and every observed SQLite open/use/close stays on the ledger thread.

### CSV import
- Persistent per-account CSV profiles: delimiter, strict encoding, one-based column choices, optional bank reference, date format, decimal mark, sign rule and optional header.
- Strict decoding with line-specific encoding errors; 5 MB/20,000-row limits; malformed rows report line, column and reason. Any error blocks the whole import until the user explicitly leaves unreadable rows out.
- Length-prefixed SHA-256 identities and payload fingerprints. Referenced rows have separate revision keys; unreferenced duplicates use per-file occurrence numbers. First-seen file/line locations never move during overlap or revision imports.
- Durable `import_row` dispositions and `import_link` history. Entry deletion only nulls link transaction IDs. Edited, recategorised or deleted imported entries never return automatically.
- Add, Link and Leave out choices persist for new, revised and possible-match rows. Forced re-add supports both referenced revisions and next-free unreferenced occurrences; one observed row may deliberately link multiple transactions.
- Exact signed minor-unit imports, including decimal-comma/reversed-sign handling and 0/2/3-decimal currencies. New entries use the appropriate uncategorised system category unless the preview assigns another active category.
- Three-day possible-match candidates, nearest-date/lowest-number ordering, unique automatic Link all pairing, and no silent fuzzy merges.
- One `BEGIN IMMEDIATE` transaction covers profile, file record, observations, links and new entries. Validation precedes writes; external lock contention and injected mid-write failure leave no partial import.
- Real Tk account/file/profile/preview/commit workflow. CSV reads run on a separate file thread; previews show dates in words and support category, Add/Link/Leave out, Link all, forced re-add and unreadable-row decisions. Register imports show their first-seen file and line.
- Each CSV file worker owns a reusable spawned I/O process and never owns a SQLite connection. The production 30-second deadline applies only to an outstanding OS operation; chunked progress resets it and encryption, parsing or other CPU work has no artificial total-runtime limit. A stalled or cancelled child is killed and joined before return or cleanup, and the same worker can serve later jobs.

### Recurrence and budgets
- Anchored DAY/WEEK/MONTH/YEAR schedules with month-end clamping, a separate last-day choice, leap-year and year-2100 handling, and local calendar dates independent of time-zone shifts.
- Durable `(rule_id, k)` POSTED/SKIPPED history. Catch-up is manual, due pages contain at most 500 entries with an overflow notice, and clock reversal, restart, repeated posting, or deleting a posted transaction cannot repost an occurrence.
- Amount edits affect only unposted occurrences. Schedule changes end the old rule and insert its replacement in one transaction; ended rules retain their history. Posting, skipping, schedule replacement, and budget writes roll back cleanly under external locks or injected failures.
- NONE/SURPLUS/ALL rollover is recomputed from budget rows and category splits rather than stored carries. Paired-NULL tombstones are distinct from zero budgets, reset rollover gaps, support first-temporary budgets, and restore an earlier amount/mode after a temporary override.
- Formula-derived worked values are NONE `20, -50, 40`; SURPLUS `20, -30, 40`; ALL `20, -30, 10`, matching the explicit formulas and current SPEC table. One thousand seeded 12-month series also check ALL and SURPLUS against their closed forms.
- Real Tk Budget and Recurring tabs include month/category feedback, budget amount/mode/scope editing, rule and due lists, balanced split editors, amount and schedule editing, end, multi-select post/skip, pending-button guards, and register origin `Rule name, recurring`.

### Monthly report and HTML export
- Exact signed-minor-unit reporting for one ledger currency (0/2/3 decimals): `Own(end) - Own(start) = income - spending + equity_flow`. `Own` includes every ASSET/LIABILITY account, including archived and system accounts.
- Start excludes every split on or after the first day; end includes the last day. Pre-period OPENING entries affect only `Own(start)`; in-period equity movements use `equity_flow`. Own-account transfers cancel, expense refunds reduce spending, and no category or history total double counts splits.
- Every EXPENSE category, including archived/system categories, shows spending, budget, carry and available using the same rollover function as the Budget tab. Bulk account, history, budget and category-spending queries avoid per-entry report work.
- Two Agg charts show signed spending by category and 12 months of income/spending. Category labels disable mathtext parsing, so `$` names stay literal.
- The real Tk Report tab displays totals, identity difference, category and own-account tables, and both charts. Save writes one escaped, self-contained HTML file with embedded PNGs and no network dependency. The save dialog and document disclose that HTML is not encrypted; named feedback says `Saved report for Month Year`.
- HTML writes use a lazy file thread, flush and atomic `.part` replacement. Injected replacement failure preserves the prior report and removes the partial file. Report action/export logs contain metadata only.

### Encrypted backup and restore
- Version 1 `.pemb` uses the exact 68-byte header, Argon2id 1.3 with NFC UTF-8 passwords, 3 passes and 256 MiB for writing, and XChaCha20-Poly1305 secretstream with the whole header as additional data. Reading accepts only 1–10 passes, 64 MiB–1 GiB and the exact chunk size, checked before key allocation.
- Every frame is decrypted and FINAL is required before use. Wrong-password, changed-header/frame, dropped, repeated, reordered, appended and truncated inputs are refused without touching the ledger. Format/version, exact schema and book checks run in memory.
- Ledger snapshots are serialised to memory without a plaintext temporary file. Backup writes go to `.part`, flush, decrypt and compare the saved file, then use five-try atomic replacement; failures preserve the previous backup and remove the partial file.
- Backup save/read file I/O uses the same spawned-process 30-second no-progress deadline and 64 KiB write chunks. Restore decryption/validation is isolated, while the actual SQLite restore remains on the single ledger thread. A timeout cannot leave a partial destination: before replacement the prior backup remains, while an already-completed atomic replacement may leave a complete new backup. The timeout dialog says to reconnect or choose another file, confirms that the ledger was not changed, and asks the user to check whether a backup save completed.
- Restore preserves `ledger-before-restore.db`, then uses SQLite's backup API on the ledger thread. External-write-lock probing uses the existing 2 s timeout; injected mid-restore failure rolls back. K4 proves all-old/all-new content after real process kills without changing K1/K2/K3/K5.
- Real Tk File-menu backup/restore workflows include password confirmation and forgotten-password warnings, pending guards, named success feedback, safety-copy deletion, restart fidelity for every persistent table, and metadata-only logs. Passwords do not appear in logs, exported HTML, encrypted backups or safe error messages.

### Populated-ledger performance
- On the seeded 100,000-entry/248,750-split ledger, paged registers use one windowed running-balance query and budgets use bulk category/month spending. Same-transaction balances, page-two balances, rollover and unbudgeted-category spending have regression coverage.
- Existing ledgers reopen with `quick_check` plus `foreign_key_check`; new ledgers and backup/restore/crash validation retain full book checks. Smoke startup polls actual ledger/Agg readiness.
- Real-Tk import previews render in event-loop batches of 25 with Import disabled until complete. Exact final benchmarks pass every SPEC target; earlier heartbeat misses and all raw observations are retained in `BENCHMARK.md`.

### Rich demo, startup, and row feedback
- Seed-`20170102` synthetic USD demo with four own accounts, 18 ordinary expense categories, 12 months ending at the injected/current date, three recurring rules, all budget modes, two distinct identical purchases, and three reusable statements. Creation is idempotent, checks the book, and never touches `ledger.db`.
- Real new-ledger Tk currency chooser offers exactly USD, EUR, GBP, INR, CAD, AUD, JPY, and KWD with precision labels. Cancellation creates no worker/file; existing ledgers skip both startup prompts and retain stored currency. JPY/KWD minor-unit persistence and launcher routing are covered.
- `test_rows.py` covers distinct identical purchases and real register, import-preview, account/category, recurring/due, budget, and report identities. `test_feedback.py` walks write actions, post-commit responses, exactly-once UI dispatch, named file feedback, and pending-control restoration. Recurring skips name their rules.

### Runtime and packaging
- Six setup/run/verify scripts. Windows has a complete hash-locked wheel file and verified runtime extraction/probe. Both macOS targets now have complete 26-pin lockfiles built from versioned PyPI metadata; every selected wheel was downloaded and SHA-256/tag checked. Fake-cache shell tests cover offline success and named missing/corrupt/unsafe artifact failures. All three target lockfiles have executed OSV audits, each with 26 queried pins and one retained Pillow finding. Mac application runtime remains **NOT RUN/not runtime-verified**.
- Deterministic source-and-verification ZIP at `dist/personal-expense-manager.zip`, with sorted members, fixed timestamps, executable shell-script bits, application/tests/scripts/documents, required `RELEASE-EVIDENCE.md`, both approved screenshots, all locks/manifests, audits, notices, and licenses; runtimes, caches, logs, ledgers, and personal data are excluded. Two consecutive builds are byte-identical.
- Packaged offline end-to-end coverage blocks sockets and exercises typed entry, import/reimport, budget, recurring post/skip, charted report/HTML export, encrypted backup/read/restore, safety copy, book checks, and restart. It uses a fresh `.venv` and a copied path containing both spaces and non-ASCII characters, with dependencies installed only from the offline hash-locked cache.

## Evidence

| Check | Result |
|---|---|
| Original TDD red | FAILED as expected: missing `pem`; `.runtime/tdd-red.log` |
| Ledger-core TDD red | FAILED as expected: missing `EntrySplit` and `pem.theme`; `.runtime/ledger-core-red.log` |
| CSV import TDD red | FAILED during collection as expected: missing `pem.importing`; `.runtime/import-red.log` |
| Import crash TDD red | FAILED in all three cases before the real child driver existed; `.runtime/import-crash-red.log` |
| Planning TDD red | FAILED during collection as expected: missing `pem.recurring` and `pem.budgets`; `.runtime/planning-red.log` |
| Report TDD red | FAILED during collection as expected: missing `pem.reporting`; `.runtime/report-red.log` |
| Report UI TDD red | FAILED as expected: Report tab/save controls did not exist; `.runtime/report-ui-red.log` |
| Backup TDD red | FAILED during collection as expected: missing `pem.backup`; `.runtime/backup-red.log` |
| Backup UI TDD red | FAILED as expected: missing `_new_backup`; `.runtime/backup-ui-red.log` |
| Runtime probe | PASS: CPython 3.14.11, SQLite 3.55.0, Tk 9.0.4 |
| `setup.bat` online / offline | PASS with hash checks, pinned runtime, fresh `.venv` and Tk/Agg smoke; personal `ledger.db` untouched |
| Focused import/privacy/UI run | PASS: **27 tests** — 23 import service tests, 3 lock/logging tests and 1 real Tk import workflow |
| D1–D14 | PASS within the 23 import service tests, including referenced duplicates/revisions, forced re-adds, deletion history, both revision orders and subsequent idempotent reimports |
| Import failure coverage | PASS: malformed CSV, strict wrong encoding, exact KWD/JPY amounts, restart persistence, external write-lock contention and injected second-entry write rollback |
| Real Tk import | PASS: real account creation, file selection, profile confirmation, worded-date preview, commit feedback, persisted profile/observation and book check |
| Focused recurrence/rollover run | PASS: **16 tests**, including anchor/leap calendars, 1,000 seeded rollover series, restart/clock-back idempotence, external locks and injected rollback |
| Real Tk planning workflow | PASS: budget this-month-only/tombstone plus recurring add, amount edit, schedule replacement, post, skip and end; persisted splits/history and book check |
| Report service | PASS: **6 tests**, including **200 seeded ledgers**, pre/current openings, first/last-day boundaries, archived/system accounts, both transfer directions, refunds, equity corrections, empty months, 0/2/3-decimal currencies, escaped offline HTML, failed-export preservation and a 3,000-entry bulk-query case |
| Real Tk report/export | PASS: real report generation, two chart images, unencrypted-save warning, escaped HTML export and named completion feedback |
| Backup service | PASS: **11 tests** covering exact header/KDF/stream parameters, NFC passwords, every header byte, every frame plus drop/swap/repeat/append/truncate/FINAL corruption, hostile allocation bounds, format/version/schema/book validation, atomic write failure, injected rollback, external-lock retry and every-table KWD restart fidelity |
| Real Tk backup/restore | PASS: encrypted save, checked restore, named feedback, old-ledger safety copy and password-free log/HTML/backup checks |
| Report instrumentation | PASS as a probe only: 3,000 entries, 40 categories, 3 samples; raw and nearest-rank query/budget/chart/total timings in `.runtime/report-probe.json`; **not** the final n=100 benchmark |
| Performance TDD red | FAILED as expected: register exceeded its SQLite-work cap; budget made 43 small spending queries; reopen called the full book check; unbudgeted spending became 0; a 5,000-row preview rendered synchronously |
| Populated-ledger benchmarks | PASS on 100,000 entries/248,750 splits: save p95 10.291 ms (n=500); register 104.933 ms (n=100); budget 125.390 ms (n=100); report 632.463 ms (n=100); 5,000-row import 317.517 ms (n=100); one-row import 16.185 ms (n=500); backup 1.780 s and restore 1.552 s (n=100); startup 2.558 s (n=100) |
| Argon2id, 3 passes | PASS p95, n=20 each: 64 MiB 90.895 ms; 256 MiB 425.736 ms; 1,024 MiB 1.914 s |
| Real-Tk heartbeat | PASS final 10 import + 10 backup runs: import p50/p95/p99/max 22.577/30.016/49.127/83.103 ms; backup 20.087/29.015/33.787/71.657 ms; final full book check PASS. Earlier max-112.119/115.117 ms FAIL runs remain disclosed in `BENCHMARK.md` |
| Post-I/O-hardening benchmarks | PASS, affected workloads only: 5,000-row CSV import p50/p95/p99/max **286.281/312.811/331.431/341.625 ms** (n=100); checked encrypted backup **1727.270/1773.807/1825.619/1835.719 ms** (n=100); real-Tk combined heartbeat **21.646/29.627/38.677/87.076 ms** (10 import + 10 backup), final book check PASS. Separate heartbeat maxima: import 87.076 ms, backup 34.355 ms. Raw JSON and commands are retained in `BENCHMARK.md` |
| Focused I/O/privacy/accessibility regression | PASS: **19 tests and 95 subtests in 26.91 s** across `test_backup.py`, `test_lock_logging.py`, `test_timeouts.py` and `test_accessibility.py`; `.runtime/hardening-focused-final.log` |
| Timeout, recovery and cleanup | PASS within the focused/full runs: deterministic CSV, backup-save and backup-read stalls; same-worker recovery; no spawned children after close; 0.10 s CPU work exceeding the injected 0.05 s I/O deadline without timing out; prior-backup/ledger preservation; `.part` cleanup; safe errors/logs and Tk pending-control restoration |
| All-action/all-failure privacy matrix | PASS within focused/fast/full runs: **34 actions with success records and 26 induced error paths**; lower-case `private-` sentinels and raw paths absent from logs; passwords absent from HTML, encrypted backups and safe errors |
| Keyboard/accessibility/scaling/layout | PASS within focused/full runs: `test_accessibility.py` has **5 tests and 9 subtests** using real Tk key events, dynamic widget states, and all six tabs at 1280×720 at 100%/150%/200%; `test_theme.py` adds **1 test and 2 subtests**. Selected tabs, readonly Combobox fields/selection/arrows, related control states and focus contrast meet 4.5:1 in both themes. Windows-only evidence; no screen-reader certification |
| Visual-state TDD red and correction | RED before correction: selected-tab and active-button maps were absent; dark readonly Combobox text/field contrast was **1.2894978311393042:1** (`#f4f6f8` on `#dcdad5`) and dark active-button contrast was **1.096857101826339:1** (`#f4f6f8` on `#eeebe7`); `.runtime/visual-state-red.log`. PASS after explicit palette maps for Notebook tabs, Comboboxes and related dynamic controls; `.runtime/db-boundary-theme-focused-final.log` |
| Corrected screenshots | PASS: the orchestrator recaptured and visually approved `docs/screenshot-light.png` and `docs/screenshot-dark.png` on **29 December 2026**. Both are real 1280×720 deterministic-sample windows and are required package members. Together with the populated benchmarks, copied-path check and `FEATURE-COMPARISON.md`, this completes SPEC slice 7's implementation items; clean-release and independent-audit gates remain separate and pending |
| Database guarantees | PASS within focused/full runs: **6 tests and 2 subtests** in `test_db.py` read back DELETE/EXTRA/foreign-key/trusted-schema/busy settings (plus fullfsync on Mac), measure the 2 s lock wait, induce max-page-count and read-only failures with safe rollback/recovery, refuse damaged/newer/foreign files byte-untouched |
| Damaged-ledger recovery and ownership | PASS: real Tk restores a checked backup into `ledger-recovered.db`, preserves damaged bytes and reopens one recovered transaction with a clean book check. **2 AST tests and 5 subtests** in `test_boundaries.py` plus one real-Tk/worker test prove transaction/import/thread boundaries |
| Final database/boundary/theme focused run | PASS: **16 tests and 18 subtests in 10.59 s** across `test_db.py`, `test_boundaries.py`, damaged recovery, runtime ownership, `test_accessibility.py` and `test_theme.py`; `.runtime/db-boundary-theme-focused-final.log` |
| Product/demo/currency/R3/R4 focused run | PASS: **10 tests and 4 subtests in 7.79 s** across `test_demo.py`, `test_currency.py`, `test_startup.py`, `test_rows.py`, and `test_feedback.py`; Ruff and mypy on 28 source files passed; `.runtime/product-slice-focused.log` |
| macOS artifact lock generation and audits | PASS: **26 pins per target**, versioned PyPI JSON retained, every selected wheel downloaded and matched to its metadata SHA-256, CPython 3.14-compatible target tags selected; `.runtime/macos-lock-build.log`, `.runtime/macos-lock-metadata/`, `.runtime/macos-lock-artifacts/`. All three targets have executed OSV lockfile audits with one retained Pillow finding each, in `audits/`. This is not macOS runtime evidence |
| Packaged offline end-to-end/reproducibility | PASS: **2 tests in 101.71 s**; byte-identical consecutive ZIP builds, required/excluded members, fresh `.venv` at Unicode/spaces path, offline cache installation, sockets blocked, all approved workflows and restart; `.runtime/offline-e2e-focused.log` |
| Final packaged offline rerun | PASS after recording final gate results: **2 tests in 35.75 s**, again proving byte-reproducible packaging and the fresh-environment Unicode/spaces offline workflow; `.runtime/offline-e2e-final-package.log` |
| Rich sample smoke and fake-cache setup | PASS: **9 tests and 2 subtests in 16.90 s**; rich sample socket-blocked startup/book checks; complete lock tags; fake-cache offline setup success plus missing/corrupt runtime/wheel and unsafe archive rejection; `.runtime/package-setup-focused-final.log` |
| Original package/UI tracer | PASS: **4 tests** covering packaged startup with sockets blocked and original UI/scaling behavior |
| `verify.bat fast` | TIMING REMEDIATION PASS: three consecutive **complete Ruff + mypy + pytest** invocations finished in **39.857 s**, **40.747 s**, and **38.050 s** wall time; pytest phases were **37.51 s**, **38.32 s**, and **35.70 s**. Each retained **84 tests and 30,345 subtests**, passed mypy on **28 source files**, and finished at least **19.253 s** below the 60 s limit. Logs: `.runtime/verify-fast-timing-final-1.log` through `verify-fast-timing-final-3.log`. Historical: visual/database/boundary run was 63.551 s complete/58.78 s pytest; an intermediate remediation run was 62.352 s complete/55.12 s pytest and therefore failed the complete-gate target. Earlier accepted runs and misses remain disclosed |
| `verify.bat full` | FINAL TIMING/PACKAGE PASS: **84 fast tests plus 49 full-only tests (133 total)**; **277.299 s** overall wall time, with embedded fast pytest **43.65 s**; `.runtime/verify-full-timing-final.log`. Includes the six database tests, two AST boundary tests, real-Tk damaged recovery and runtime ownership, dynamic visual-state tests, K1–K5, all real Tk workflows, required release-evidence/screenshot package assertions, deterministic packaging and fresh-environment offline end-to-end. Historical visual/database/boundary checkpoint: 133 total in 300.554 s with 56.67 s embedded fast pytest; prior product/package checkpoint: 120 total in 263.800 s |
| K1 | PASS: 50 kills, 50 committed entries confirmed, 50 clean relaunches, 100 book checks; phases 20/12/18; `.runtime/k1-evidence.log` |
| K2 | PASS: hot journal observed; after recovery 0 import files/rows/links/transactions; two clean relaunches; `.runtime/k2-evidence.log` |
| K3 | PASS: kill after COMMIT before message; reimport added 0 and found 100 already present; `.runtime/k3-evidence.log` |
| K4 | PASS: hot-journal kill recovered all-old content; post-restore/pre-feedback kill retained all-new content; schema/version plus complete SQLite-dump content hashes matched, safety copy matched old content, 4 clean relaunches and 4 book checks; `.runtime/k4-evidence.log` |
| K5 control | PASS: `journal_mode=OFF` produced no hot journal, so the K2 safety precondition fails as required; `.runtime/k5-evidence.log` |
| Packaged-copy smoke | Historical tracer PASS: copied path contained spaces, sockets blocked, two entries persisted, and encrypted backup/restore/restart passed. Superseded for the current rich demo by the product/package focused and final full-gate evidence above |
| Fast-suite profiling/remediation | PASS without removing tests, subtests, seeds or assertions: the identical 500-entry corruption fixture is generated once, with a separate copied ledger per test and unchanged Argon2id/corruption coverage. The 205-entry pagination fixture now commits once rather than 205 times, reducing that test from **2.07 s** to **0.26 s**. Import/recurrence/budget disposable setup alone avoids fsync and restores EXTRA before every operation under test; the D12 matrix retains all six variants and fell from **1.83 s** to **0.53 s**. A template-copy alternative was measured, found slower, and reverted. Focused timing remediation: **44 tests and 22 subtests in 12.72 s** (`.runtime/timing-disposable-fixtures-focused.log`). Earlier backup fixture reuse remains PASS: **11 tests and 92 subtests**; focused backup time fell from **31.17 s** originally and **20.68 s** after fixture reuse to **13.21 s** |
| Intel Mac and Apple Silicon | NOT RUN — not runtime-verified |

### Final I/O-hardening commands

Executed from the repository root; output was captured with `tee` in the named logs.

```bash
.venv/Scripts/python.exe -m ruff check pem tests scripts
.venv/Scripts/python.exe -m mypy
.venv/Scripts/python.exe -m pytest tests/test_backup.py tests/test_lock_logging.py tests/test_timeouts.py tests/test_accessibility.py -o addopts='' -q
cmd.exe //c "verify.bat fast"
cmd.exe //c "verify.bat full"
```

The combined final static/focused invocation took **29.280 s** wall time; the focused pytest phase took **26.91 s**. Standalone fast took **51.536 s** wall time (**48.97 s** pytest); full took **186.915 s** wall time and included **48.06 s** fast pytest plus all **19 full-only tests**. The three affected benchmark invocations took **31.948 s**, **175.034 s** and **72.140 s** wall time respectively.

### Final product/package commands

Executed from the application root after the product/package changes; logs use the filenames in the evidence table.

```bash
.venv/Scripts/python.exe -m pytest tests/test_demo.py tests/test_currency.py tests/test_startup.py tests/test_rows.py tests/test_feedback.py -o addopts='' -q
.venv/Scripts/python.exe -m pytest tests/test_offline_e2e.py -o addopts='' -q
.venv/Scripts/python.exe -m pytest tests/test_smoke.py tests/test_setup_scripts.py -o addopts='' -q
.venv/Scripts/python.exe -m ruff check pem tests scripts
.venv/Scripts/python.exe -m mypy
cmd.exe //c "verify.bat fast"
cmd.exe //c "verify.bat full"
```

Final standalone fast pytest took **52.15 s**. Full took **263.800 s** overall and included **54.62 s** fast pytest plus **36 full-only tests**. No unrelated timed-service or heartbeat benchmark was rerun because this slice does not change those workloads.

### Final visual/database/boundary commands

Executed from the application root; output was captured in the named current logs.

```bash
.venv/Scripts/python.exe -m pytest tests/test_db.py tests/test_boundaries.py tests/test_backup_ui.py::DamagedLedgerRecoveryTests tests/test_ui_core.py::RuntimeOwnershipTests tests/test_accessibility.py tests/test_theme.py -o addopts='' -q
.venv/Scripts/python.exe -m ruff check pem tests scripts
.venv/Scripts/python.exe -m mypy
cmd.exe //c "verify.bat fast"
cmd.exe //c "verify.bat full"
```

The focused invocation took **12.330 s** wall time and **10.59 s** in pytest. Standalone fast took **63.551 s** wall time and **58.78 s** in pytest. Full took **300.554 s** overall, included **56.67 s** fast pytest, and ran **49 full-only tests**. The new database and AST boundary suites are explicitly included in the full command in both `verify.bat` and `verify.sh`; no existing fast test was removed. No unrelated benchmark was run.

### Final timing/package commands

Executed from the application root after the complete-gate timing profile:

```bash
.venv/Scripts/python.exe -m pytest tests/test_ledger_core.py -o addopts='' -q --durations=10
.venv/Scripts/python.exe -m pytest tests/test_import.py tests/test_recurrence.py tests/test_rollover.py tests/test_ledger_core.py -o addopts='' -q --durations=15
cmd.exe //c "verify.bat fast"  # run 1; .runtime/verify-fast-timing-final-1.log
cmd.exe //c "verify.bat fast"  # run 2; .runtime/verify-fast-timing-final-2.log
cmd.exe //c "verify.bat fast"  # run 3; .runtime/verify-fast-timing-final-3.log
cmd.exe //c "verify.bat full"
.venv/Scripts/python.exe -m pytest tests/test_smoke.py -o addopts='' -q
```

The profiled complete pre-remediation gate took **51.866 s** wall time and **48.90 s** in pytest. A subsequent intermediate run took **62.352 s** complete and **55.12 s** in pytest, which is retained as a complete-gate timing failure. After durable fixture batching and controlled disposable setup, the three required complete runs took **39.857 s**, **40.747 s**, and **38.050 s**, with pytest phases **37.51 s**, **38.32 s**, and **35.70 s**. The final full gate passed **133 total tests** in **277.299 s**, with its embedded fast pytest phase at **43.65 s**. No test, subtest, seed, static check, required wait or assertion was removed, and no unrelated benchmark was run.

## Not implemented / not fully proven
Three consecutive complete fast gates now pass the 60 s target with at least 19.253 s margin and retained coverage. The 30-second no-progress CSV/backup deadline has deterministic stall, recovery, privacy and Tk evidence; the all-action/all-failure privacy matrix passes. Database failure/recovery, ownership-boundary and real-Tk dynamic-contrast gaps have focused/full Windows evidence. The rich demo, startup currency choice, R3/R4 matrices, deterministic verification package, complete offline workflow, genuine macOS lockfile artifacts and all three executed OSV audits are implemented. Both corrected screenshots were recaptured and visually approved, so SPEC slice 7's implementation items are complete. Accessibility evidence is Windows-only and does not certify screen readers or every platform/theme/browser-like zoom combination. Comprehensive responsiveness beyond the measured import/backup heartbeat, exact clean-release setup/verification and evidence-matrix results, independent review and all macOS application runtime validation remain pending. Power-loss durability is not claimed. No complete clean R1–R15 or release-ready claim is made.

## Historical next feature slice
Fresh independent clean-tree verification, exact-release evidence completion, independent review and platform validation. The file-deadline, privacy-matrix, timeout/accessibility, database/boundary, screenshot/documentation and dependency-audit implementation slices are complete; macOS application runtime and power-loss claims remain unverified.
