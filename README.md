# Personal Expense Manager

In Register, select an asset or liability and choose **Check statement**. Enter the inclusive closing date
and the signed balance in the ledger currency. For example, enter -45.25 for a card debt of 45.25.
Enter compares and Escape closes. The check includes pending entries recorded through that day.
The difference is statement minus ledger. Up to five recent transactions whose exclusion would close
the gap appear by ID and date. Inspect each against the statement. Equal totals can hide offsetting
errors. The check saves no statement data and never changes, clears or removes entries.

A local, single-user desktop ledger for exact personal accounting, CSV statement imports, recurring entries, rollover budgets, monthly reports, and encrypted backups.

**Status:** blocked after three correction rounds. Clean Windows functional tests passed. Fast verification time, startup latency and UI responsiveness missed their limits. See STATUS.md for the measured candidate.

The main workflows are implemented and have Windows working-tree test evidence. This is not yet a complete R1–R15 or release-gate sign-off. In particular, do not read the current results as accessibility certification, power-loss durability proof, or macOS verification. `STATUS.md` is the status record; `BENCHMARK.md` contains the raw performance evidence.

## What is implemented

- **Exact double-entry ledger.** Signed integer minor units throughout the accounting path; no binary floating-point amounts or silent rounding. Each new personal ledger explicitly asks for USD, EUR, GBP, INR, CAD, AUD, JPY, or KWD before its file is created. Existing ledgers retain their stored currency.
- **Accounts, categories, and entries.** Add, rename, archive/restore, and safeguarded delete; balanced entries and transfers with 2–100 splits; edit and delete; stable entry numbers; paged registers with running balances and typed/import/recurring origins.
- **CSV statement import.** Per-account delimiter, encoding, column, reference, date, decimal-mark, sign, and header profiles. The preview shows dates in words and requires explicit Add, Link, or Leave out decisions where needed. Imports are transactional and limited to 5 MB or 20,000 rows.
- **Durable duplicate handling.** Reimporting the same rows adds nothing; overlapping files add only missing occurrences; two genuine identical purchases can coexist. Bank-reference revisions, forced re-adds, deleted linked entries, and prior decisions remain recorded. The app does not silently fuzzy-merge entries.
- **Recurring entries.** Anchored daily, weekly, monthly, and yearly schedules, including month-end and leap-year handling. Due occurrences are posted or skipped manually; posted/skipped history prevents reposting after restart, clock reversal, or deletion of a posted entry.
- **Budgets and rollover.** NONE, SURPLUS, and ALL modes, temporary overrides, zero budgets, and explicit unbudgeted tombstones. Carry is recomputed from entries rather than stored, so correcting an old entry updates later months.
- **Monthly reports.** Income, spending, net, category budget/carry/available figures, account balances, an exact Own reconciliation, and two charts. Save creates one escaped, self-contained HTML file with embedded PNG images.
- **Encrypted backup and restore.** Checked `.pemb` writes, in-memory validation before restore, and a retained pre-restore safety copy.
- **Desktop behavior.** Tk light/dark palettes, keyboard bindings, pending-write guards, a second-instance lock, metadata-only rotating logs, and matplotlib Agg charts rendered to PNG.

There is no external API, bank connection, account system, telemetry, Docker profile, or application update service.

## Platform and verification status

| Platform | Setup/runtime status | Recorded application checks |
|---|---|---|
| Windows x64 | **Runtime-verified.** CPython 3.14.11, SQLite 3.55.0, and Tk 9.0.4 probes passed. Online and offline setup passed with hash checks. | Clean online and offline setup and 136 tests passed. Timing targets failed. Independent review pending. |
| Intel macOS (`macos-x64`) | **Not runtime-verified.** Scripts, a runtime manifest, and a complete 26-pin wheel lockfile exist; downloaded wheels matched their versioned PyPI hashes. | Application NOT RUN. OSV audit executed for all 26 pins; one retained Pillow finding. |
| Apple Silicon macOS (`macos-arm64`) | **Not runtime-verified.** Scripts, a runtime manifest, and a complete 26-pin wheel lockfile exist; downloaded wheels matched their versioned PyPI hashes. | Application NOT RUN. OSV audit executed for all 26 pins; one retained Pillow finding. |

The macOS commands below describe the intended counterparts, not verified platform support. Artifact generation and fake-cache shell tests do not run the application on a Mac.

## Setup on Windows

Use a Windows x64 machine with PowerShell and the Windows `tar.exe`. Full verification also needs POSIX sh or Git for Windows for the simulated Mac setup tests. A system Python installation is not required: setup uses the pinned python-build-standalone runtime and creates a local `.venv`.

From the application directory in Command Prompt:

```bat
setup.bat
```

Online setup downloads missing runtime and wheel artifacts, verifies their pinned SHA-256 hashes, rejects unsafe archive members, creates `.venv`, installs from the hash-locked wheel cache with `--no-index --require-hashes`, creates the synthetic sample ledger, and performs a Tk/Agg smoke launch. It does not install a registry entry or require an administrator-level Python installer.

Setup recreates `.venv`; it does not touch the personal `.runtime\ledger.db`.

## Run

```bat
run.bat
```

If no personal ledger exists, the welcome dialog offers **Start my ledger**, **Look around with sample data**, or **Cancel**. Starting a personal ledger opens a currency chooser showing all eight supported currencies and their decimal precision. Cancelling either dialog leaves no `ledger.db`; reopening an existing ledger does not ask again.

To open the demo directly:

```bat
run.bat sample
```

`run.bat full` is intentionally rejected: this application has only one profile.

### What the demo actually contains

Setup creates `.runtime\sample.db` deterministically from seed `20170102`, with:

- four own accounts, 18 ordinary expense categories, and synthetic salary/opening activity;
- 12 months ending on the setup date, including deterministic purchases and recurring salaries;
- `Rent`, `Internet`, and `Gym membership` recurring rules;
- budgets covering NONE, SURPLUS, and ALL rollover modes;
- two distinct, identical synthetic `Blue Bicycle Cafe` purchases for USD 8.75 on the setup date;
- reusable `sample-clean.csv`, `sample-overlapping.csv`, and `sample-with-errors.csv` statements under `.runtime\sample-statements`.

The window displays a **SAMPLE DATA** banner, and edits remain in `sample.db`, not `ledger.db`. The sample is persistent rather than reset on every launch. Recreating an already populated sample preserves its records and rewrites only the synthetic statement files.

## Screenshots

These 1280×720 screenshots show the Tk interface with the sample ledger and the corrected dynamic theme.

![Personal Expense Manager in the light theme](docs/screenshot-light.png)

![Personal Expense Manager in the dark theme](docs/screenshot-dark.png)

## Verify

Run these from the full source checkout after setup:

```bat
verify.bat fast
verify.bat full
```

With no argument, `verify.bat` defaults to `fast`.

- `fast` runs Ruff, mypy, and the unit/service suite without network package installation.
- `full` runs `fast` and then the real Tk, packaged-copy, scaling, import/planning/report/backup UI, and K1/K2/K3/K4/K5 process-kill tests. A working display is required; a missing display is not a successful skip.

Recorded Windows results:

- Fast: Ruff and mypy passed on **28 source files**; **84 tests and 30,345 subtests passed** in each run. Three consecutive **complete** `verify.bat fast` invocations took **39.857 s**, **40.747 s**, and **38.050 s** wall time; their pytest phases took **37.51 s**, **38.32 s**, and **35.70 s**. Every complete invocation is strictly below the **60 s** limit with at least **19.253 s** margin. Earlier accepted runs and timing misses remain disclosed in `STATUS.md`.
- Full: **133 total tests passed**—84 fast tests plus 49 full-only tests—in **277.299 s** overall. The embedded fast pytest phase took **43.65 s**; `.runtime/verify-full-timing-final.log` retains the complete result.
- K1–K5 process-kill and rollback checks passed as detailed in `STATUS.md`. These are process-kill tests, **not power-loss tests**.

## Offline setup and operation

After a successful online setup has populated the runtime and wheel caches:

```bat
setup.bat offline
```

Offline setup uses `.tools\python-3.14\windows-x64` and `.tools\cache\wheels\windows-x64`. A missing or corrupt runtime archive or wheel fails by name; setup does not silently download a substitute. It still rebuilds `.venv` from cached, hash-checked artifacts.

Normal application workflows run without network access. Packaged tests block sockets and cover sample startup and persistence plus a separate end-to-end workflow: typed entry, import and idempotent reimport, budget, recurring post/skip, charted report and HTML export, encrypted backup/read/restore, safety copy, book checks, and restart. The end-to-end proof runs from a copied source path containing both spaces and non-ASCII characters, in a fresh `.venv` installed exclusively from the hash-locked offline wheel cache.

`PEM_DATA_DIR` relocates the runtime data directory used by `run` and `verify`. For example, in PowerShell:

```powershell
$env:PEM_DATA_DIR = "D:\ExpenseData"
.\run.bat
```

The default is the application's `.runtime` directory. The run scripts also place matplotlib's cache below that data directory.

## macOS command counterparts

These commands are provided for the intended Intel and Apple Silicon ports:

```sh
chmod +x setup.sh run.sh verify.sh
./setup.sh
./setup.sh offline
./run.sh
./run.sh sample
./verify.sh fast
./verify.sh full
```

The scripts select `macos-x64` or `macos-arm64` from `uname -m` and use `curl`, `shasum`, and `tar`. Both complete requirements lockfiles are present and their selected CPython 3.14-compatible wheels have been hash-checked against versioned PyPI metadata. **The scripts and application have not been runtime-verified on either Mac architecture.** Fake-cache shell tests verify offline-cache acceptance, named missing/corrupt artifact failures, and unsafe archive rejection; they are not Mac runtime evidence.

## Source package

Build the reproducible source ZIP from the full source checkout after setup:

```bat
.venv\Scripts\python.exe scripts\package.py
```

Output:

```text
dist\personal-expense-manager.zip
```

The archive contains application source, tests, benchmarks and utility scripts, specifications and release documents including `RELEASE-EVIDENCE.md`, all three lockfiles and runtime manifests, audit evidence, third-party notices, license texts, and both approved documentation screenshots. Members are sorted and timestamped deterministically; two consecutive builds are byte-identical, and `.sh` executable bits are preserved. It excludes runtimes, wheel caches, virtual environments, ledgers, logs, and other personal data. It is a **source-and-verification bundle**, not a standalone executable or installer: a recipient must run setup and either download the pinned artifacts or supply an already populated verified cache.

Packaged smoke passed from a directory containing spaces. The complete offline test also passed from a path containing both spaces and non-ASCII characters, using a newly created `.venv` rather than an environment copied from the original path.

## Data, recovery, and privacy

Default files under `.runtime` include:

| File | Purpose |
|---|---|
| `ledger.db` | Personal live ledger; plain SQLite, not encrypted by the application. |
| `sample.db` | Persistent synthetic demo ledger. |
| `ledger-before-restore.db` | One unencrypted safety copy retained before restore. |
| `app.log` | Rotating action metadata log, 1 MB × 3 files. |
| `ledger.db.lock` | Empty operating-system lock file used to refuse a second live owner. |
| `ledger.db-journal` | Transient SQLite rollback journal; can remain after a process kill. |

After a crash, keep `ledger.db` and any `ledger.db-journal` together so SQLite can recover on the next launch. Use the application's checked backup workflow rather than treating a casual live-file copy as an encrypted backup.

Logs are designed to contain action names, timing, counts, result, exception type, SQLite error metadata, and code location—not names, amounts, notes, paths, passwords, or raw exception messages. The privacy matrix exercises **34 successful actions and 26 induced failures** with hostile private markers and paths; it also checks passwords in HTML, encrypted backups, and safe errors.

## Backup security

The version 1 `.pemb` format uses:

- Argon2id 1.3 over an NFC-normalised UTF-8 password;
- 3 passes and 256 MiB for new backups;
- XChaCha20-Poly1305 secretstream, with the complete header authenticated as additional data;
- a 68-byte versioned header and framed streaming encryption;
- full decrypt, FINAL-tag, format/version, exact-schema, and book validation before restore.

Passwords must contain at least 12 characters and are never stored or logged. **A forgotten backup password cannot be recovered.** Python also cannot reliably wipe every copy of a password from process memory.

Backup creation serialises the database to memory without a plaintext temporary database, writes a `.part` file, flushes it, reads it back, decrypts and compares it, and only then replaces the prior backup. Restore keeps `ledger-before-restore.db` before using SQLite's backup API in a destination transaction.

Important boundaries:

- **The live ledger is not encrypted.** Use operating-system disk encryption such as BitLocker or FileVault where appropriate.
- **The restore safety copy is not encrypted.** Delete it through **File > Delete safety copy** when it is no longer needed.
- **Saved HTML reports are not encrypted.** The save dialog warns about this; store and share reports accordingly.
- Wrong passwords and early authentication damage intentionally produce the same safe error. Later authenticated-stream damage is reported as file damage.
- Process-kill recovery is tested; sudden machine power loss is not tested and is not claimed.

## Architecture

The application is one Python package, `pem`, with no external service:

```text
Tk main thread (ui, dialogs, themes)
        |
        v
One ledger worker thread ------> service / importing / recurring / budgets / reporting
        |                                  |
        |                                  +--> pure domain rules and exact money
        |                                  +--> repo SQL
        v
      db.tx -----------------------------> STRICT SQLite ledger

Separate CSV/backup spawned-process workers -> no-progress-bounded file reads/writes and cryptography
Separate report file thread ------------> checked HTML export
Tk main thread <----------------------- matplotlib Agg PNG chart images
```

Key boundaries:

- `domain.py` is pure and uses signed integer minor units.
- Only `db.py` begins, commits, or rolls back application transactions. `repo.py` contains SQL but no transaction control; the UI does not import either module.
- `worker.py` owns the only application database connection on one ledger thread. Tk widgets remain on the main thread.
- `schema.sql` uses STRICT tables, split-maintenance triggers, and a deferred foreign key so SQLite rejects incomplete or unbalanced entries at commit.
- CSV and backup OS operations run in reusable spawned processes with a 30-second no-progress deadline; stalled children are killed and joined before cleanup. SQLite remains on the ledger thread, and restore's database write is not moved into the file process.
- Report export uses a separate file thread. Report exports and backups use checked `.part` replacement.
- `lock.py` refuses a second live ledger owner; `audit.py` records metadata-only action logs.

The rollback journal uses `synchronous=EXTRA`, foreign keys are enabled, and a 2-second SQLite busy timeout handles contention from other tools. Success feedback is issued after commit.

## Performance snapshot

These are recorded **working-tree measurements**, not release sign-off. The generated ledger contained **100,000 entries and 248,750 splits**, with 40 budgeted expense categories over 10 years. The host was Windows 11 AMD64 with 12 logical CPUs and approximately 16.8 GB RAM, running CPython 3.14.11, SQLite 3.55.0, and Tk 9.0.4.

All values below are nearest-rank p95 results; every measured target passed in this snapshot.

| Workload | Samples | p95 | Target |
|---|---:|---:|---:|
| Save one split entry, including disk flush | 500 | 10.291 ms | < 100 ms |
| Open first 200 register rows with balances | 100 | 104.933 ms | < 200 ms |
| Budget screen, 40 categories and 10 years | 100 | 125.390 ms | < 300 ms |
| Monthly report with both charts | 100 | 632.463 ms | < 1.5 s |
| Import 5,000 rows, half already present | 100 | 312.811 ms | < 5 s |
| Import one row | 500 | 16.185 ms | < 200 ms |
| Encrypted backup with read-back check | 100 | 1.774 s | < 6 s |
| Encrypted restore | 100 | 1.552 s | < 6 s |
| Launch to usable Tk/Agg window | 100 | 2.558 s | < 3 s |
| Argon2id, 3 passes, 64 MiB | 20 | 90.895 ms | < 1 s |
| Argon2id, 3 passes, 256 MiB | 20 | 425.736 ms | < 4 s |
| Argon2id, 3 passes, 1,024 MiB | 20 | 1.914 s | < 16 s |

Across the post-I/O-hardening set of 10 real-Tk import and 10 real-Tk backup runs, the longest 20 ms-heartbeat gap was **87.076 ms**, passing the strict **< 100 ms** target. The final full book check passed. Earlier 112.119 ms and 115.117 ms failures and the prior 83.103 ms accepted run remain disclosed in `BENCHMARK.md`, along with raw observations, exact commands, percentile method, and remediation.

These results must be rerun against the exact final release tree. They do not establish comprehensive responsiveness, every bounded-wait case, macOS behavior, accessibility certification, or power-loss durability.

## Known limitations and unfinished proof

- This is an in-progress implementation, not a final release or independent-review PASS.
- Intel Mac and Apple Silicon applications have not been run. Their lockfiles are artifact-validated and all three targets have executed OSV audits with one retained Pillow finding; macOS runtime verification remains missing.
- Screen-reader accessibility is not provided by the pinned Tk 9.0 runtime. Windows real-Tk keyboard, focus, contrast-state, long-content, and 100%/150%/200% scaling tests pass, but this is not screen-reader certification or proof on other platforms.
- The fast gate passed after fixture-reuse remediation with retained coverage. Final clean-tree timing evidence is still required.
- Import/backup heartbeat measurements and deterministic 30-second no-progress stall/recovery tests pass. They do not prove responsiveness for every possible workload or platform.
- On Windows, moving the window between monitors with different scale factors can look soft because Windows stretches it.
- The live SQLite ledger, restore safety copy, and exported HTML report are not application-encrypted.
- A forgotten `.pemb` password is unrecoverable.
- Recurring entries become due but are never posted automatically; the user must post or skip them.
- If one statement ends partway through a day and the next contains only the remainder, an identical second purchase can be classified as already imported. It is listed for explicit forced re-add rather than silently discarded.
- Agg chart images do not provide interactive zooming.
- Synthetic statements cannot reproduce every real bank's CSV quirks.
- One ledger has one currency and one local user. Currency is explicitly chosen when a personal ledger is created and remains fixed for that ledger. Bank feeds, OFX/QIF, automatic categorisation, text search, reconciliation, investments, tax handling, nested categories, tags, and undo are outside the approved feature set.
- Power-loss durability is not tested or claimed.

For exact test counts and partial-coverage notes, read `STATUS.md`. For benchmark provenance and raw data, read `BENCHMARK.md`. For outstanding release work and audit status, read `RELEASE-NOTES.md`. The documentation-based GnuCash/Actual Budget comparison is in `FEATURE-COMPARISON.md`; exact dependency audit evidence is in `SECURITY-AUDIT.md` and `audits/`; license texts and source offers are in `THIRD-PARTY-NOTICES.md` and `licenses/`.
