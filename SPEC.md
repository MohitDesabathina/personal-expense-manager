# Personal Expense Manager specification

Status: approved on 2026-12-27 under the portfolio approval
Tier: S
Folder: `2017/02-personal-expense-manager`. Versions checked 2026-12-27.

## Problem and users

One person wants to know where the money went this month, whether a budget still has room, and that last year's records are safe. They have a few accounts, download CSV statements from their bank, and work alone on one computer.

The app must never lose or invent a cent, never add the same bank row twice without asking, never drop a real second purchase silently, and never confirm something that a crash then loses.

## Scope

**In:** accounts, split transactions, budgets with rollover, bank CSV import with duplicate detection, recurring entries, encrypted backup and restore, monthly report.

| Out | Reason |
|---|---|
| Several currencies in one ledger | Needs exchange rates. Each ledger has one currency, chosen at the start: USD, EUR, GBP, INR, CAD, AUD, JPY (0 decimals) or KWD (3 decimals) |
| Bank connections, OFX/QIF, automatic categorising, text search, reconciliation, investments, tax | Not in the approved features |
| Nested categories, tags, undo | Not in the approved features. Deleting asks first and names the item |
| Encrypting the live ledger file | SQLite as shipped with Python has no encryption. Backups are encrypted; the live file relies on disk encryption (BitLocker, FileVault). The README says so |
| Forgotten backup password | No recovery is possible. The backup dialog says so before the password is chosen |
| Screen readers | Tk gained support in 9.1 [S1]; the recommended Python build carries Tk 9.0. The README lists this as a limit |

## Requirements

Tests are in `tests/`. "Book check" means: recompute every transaction's sum and split count from the raw rows, compare them with the stored columns, and run `integrity_check` and `foreign_key_check`.

| ID | Requirement | Proven by |
|---|---|---|
| R1 | Money is whole minor units from input to screen. No float touches an amount, and nothing is rounded; input with too many decimals is refused | `test_money.py`: tables for 0, 2 and 3 decimals, 10,000 seeded round trips; a source scan that fails on `float(`, `REAL` or `round(` outside `charts.py` |
| R2 | SQLite itself refuses to commit a transaction whose splits do not add up to zero, or that has fewer than two | `test_invariants.py`, writing raw SQL past the app |
| R3 | Every row a user sees can be told from every other and carries the name the user knows | `test_rows.py`: two identical coffees on one day, on every list and in every message |
| R4 | Every action that changes data confirms once what changed, by name | `test_feedback.py` walks the list of write actions and fails if one has no message |
| R5 | Importing the same file again adds nothing. Overlapping files add only the new rows. Two real identical purchases are both kept. A forced re-add, a changed-reference decision and a deleted linked entry remain decided on reimport | `test_import.py`, D1 to D14 |
| R6 | An import is all or nothing, and lists every unreadable row with line, column and reason | `test_import.py` |
| R7 | Recurring dates never drift at month ends, and no occurrence is posted twice whatever the clock or time zone does | `test_recurrence.py` |
| R8 | Rollover matches the formulas below for all three modes, and an unbudgeted tombstone has no available or carry figure and resets the next budget's carry | `test_rollover.py`: worked example, 1,000 seeded series against the closed forms, and the tombstone boundary cases |
| R9 | A confirmed change survives a killed process; an unconfirmed one is wholly present or wholly absent | `test_crash.py`, K1 to K5 |
| R10 | A changed, shortened, reordered or extended backup, or a wrong password, is refused and the ledger is untouched | `test_backup.py`: every header byte, one byte in every frame, dropped, swapped and appended frames |
| R11 | For every month, `Own(end) - Own(start) = income - spending + equity_flow`, using the exact sums below | `test_report.py` on 200 seeded ledgers, including the stated opening, boundary, transfer, refund, equity, archive and empty-month cases |
| R12 | Logs contain no names, amounts, notes, paths or passwords | `test_lock_logging.py` runs every UI/file-worker action and induced failures with marker values, then checks structured outcomes and searches the log |
| R13 | The window stays responsive during long work, and no wait is unlimited | The measured 20 ms heartbeat evidence in `BENCHMARK.md`; `test_timeouts.py` covers stalled file operations, recovery and Tk pending-state restoration |
| R14 | Every action works from the keyboard. Text contrast is at least 4.5:1 in light and dark. Nothing is cut off at 100%, 150% and 200% scale | `test_accessibility.py`, `test_ui_core.py`, `test_theme.py`; no screen-reader certification is claimed |
| R15 | Data survives a restart, and the app makes no network connection | `test_smoke.py` and `test_offline_e2e.py`; packaged runs block sockets, and the latter uses a fresh environment at a copied path containing spaces and non-ASCII characters |

## Architecture

```mermaid
flowchart LR
  U[User] --> UI[ui: Tk, main thread]
  UI -->|jobs| Q[one ledger thread]
  Q --> S[service: entries, import, recurring, budget, report]
  S --> D[domain: money, recurrence, rollover, duplicate rule]
  S --> R[repo: SQL]
  Q --> T[db.tx]
  R --> DB[(ledger.db)]
  T --> DB
  UI -->|file jobs| F[file thread]
  F --> C[backup codec]
  F --> X[CSV and backup files]
  UI --> G[charts: matplotlib Agg to PNG]
```

- One process, one Python package `pem`. `domain` has no I/O and never reads the clock.
- Only `db.tx` begins, commits or rolls back (`test_boundaries.py`). `ui` does not import `repo` or `sqlite3`.
- The ledger thread owns the only database connection. Tk widgets are touched only on the main thread.
- Slow or removable disks can stall, so CSV and backup files are read and written by a separate file worker that owns a spawned file-I/O process and never holds the database. The parent applies the 30-second deadline only to outstanding OS operations, not total CPU time; on a stall it kills and joins that process before partial-file cleanup or any retry.
- Charts are drawn by matplotlib's Agg renderer into a PNG and shown by Tk (ADR 5).

## Data model

All tables are `STRICT`. Amounts are `INTEGER` minor units; dates are `TEXT` `YYYY-MM-DD` with no time.

| Table | Columns and constraints |
|---|---|
| `book` | one row: currency, decimals, created_at_utc |
| `account` | id, kind ASSET, LIABILITY, INCOME, EXPENSE or EQUITY, name, name_key UNIQUE, system, archived |
| `txn` | id AUTOINCREMENT (shown as "#1042"), on_date, payee, note, source TYPED, IMPORT, RECURRING or OPENING, imbalance, split_count, defect |
| `split` | id, txn_id FK cascade, account_id FK, position, memo, amount CHECK (non-zero, within +/-999,999,999,999) |
| `budget` | (category_id, from_month) PK, amount NULL, rollover NULL; CHECK either both are NULL (unbudgeted tombstone), or amount is a nonnegative INTEGER and rollover is NONE, SURPLUS or ALL |
| `recurring` | id, name, name_key UNIQUE, unit DAY, WEEK, MONTH or YEAR, every 1 to 99, anchor, month_end, until NULL, payee, note, ended |
| `recurring_split` | rule_id FK, position, account_id FK, memo, amount |
| `recurring_done` | (rule_id, k) PK, due_on, state POSTED or SKIPPED, txn_id NULL, FK SET NULL |
| `import_profile` | account_id PK, delimiter, encoding, column choices, date format, decimal mark, sign rule |
| `import_file` | id, account_id, file_name, sha256, imported_at_utc, rows_added |
| `import_row` | id, (account_id, key) UNIQUE, identity_key, payload_sha256, first_file_id FK, first_line_no, bank_date, bank_amount, bank_text, disposition UNDECIDED, LINKED or LEFT_OUT |
| `import_link` | id, import_row_id FK, txn_id NULL FK SET NULL; no uniqueness constraint on the pair, so deliberate multiple links are representable |
| `zero` | v PRIMARY KEY CHECK (v = 0); holds the single row 0 |

- **Accounts and categories share one table.** Income and expense rows are what the user calls categories. A transfer or card payment is a transaction between two own accounts, so it never counts as spending.
- **Signs:** money into an account and spending in a category are positive; money out and income are negative. The user never sees this: spending and income show as positive numbers, money owed as a negative balance.
- `name_key` is the name after NFKC, trimming, collapsing spaces and case folding.
- `on_date IS date(on_date)` rejects 30 February. It uses `IS` because a CHECK that evaluates to NULL passes [S2].
- `application_id` marks the file as ours and `user_version` is 1. Another app's file or a newer version is refused untouched. A future version 2 must bring a migration, because this is user data.
- An account or category in use cannot be deleted. It can be archived: hidden from pickers, kept in reports.

**How SQLite enforces the split rule.** A CHECK cannot see other rows, and a trigger fires too early, after the first split. Deferred foreign keys are checked at COMMIT [S3], so:

1. `txn.defect` defaults to 1 and is a `DEFERRABLE INITIALLY DEFERRED` foreign key to `zero(v)`.
2. Triggers on `split` insert, delete and amount change keep `imbalance` and `split_count` up to date, and set `defect` to 0 only when the sum is 0 and there are at least two splits. Moving a split to another transaction is refused.
3. If any `defect` is 1 at COMMIT, no parent row matches and the commit fails. SQLite then leaves the transaction open [S3], so `db.tx` always rolls back.

`test_invariants.py` tries: no splits, one split, a sum off by one unit, a changed amount, a deleted split, and a moved split. Dropping the triggers must make the book check fail; this control shows that the check works. Raw SQL that writes `defect` directly can cheat, so the book check also runs on restore and in every crash test.

## API or UI contracts

No external API. One window: Accounts, Register, Budget, Recurring, Import, Report. Backup and restore are in the File menu. A new personal ledger explicitly asks for one of USD, EUR, GBP, INR, CAD, AUD, JPY or KWD before its file is created; cancelling leaves no ledger. An existing ledger keeps its stored currency, and the synthetic sample is USD. `test_startup.py` and `test_currency.py` prove the real dialog, cancellation, precision and reopen behavior.

**What identifies a row**

| List | Always shown |
|---|---|
| Accounts, categories, recurring | The unique name |
| Register | Number, date, payee, category or "Split (3)", amount, running balance, and origin: "typed", "statement-may.csv line 12", "Rent, recurring" |
| Import preview | Line number, date in words, bank text, amount, status and the reason for it |
| Due entries | Rule name and due date |
| Budget, report | Category name and month |

| Action | Success message (example) | Refused when |
|---|---|---|
| Add, edit, delete entry | "Saved #1042: Corner Market, 45.20 on 3 May 2026" | Splits do not add up (shows the difference and a "Put the rest here" button); bad date or amount |
| Set category on selected entries | "Moved 12 entries to Groceries" | One is a split or a transfer (named) |
| Add, rename, archive, delete account or category | "Added account Everyday Card" | Name in use; still in use (delete) |
| Set budget: this month only, or from this month on | "Groceries: 400.00 from May 2026, leftover carries over" | Negative amount |
| Add, change or end a rule; post or skip due entries | "Posted 3 entries: Rent, Phone, Gym" | Rule splits do not add up |
| Import | "Added 41, linked 2, already there 57, left out 1, from statement-may.csv" | An undecided row; file over 5 MB or 20,000 rows |
| Back up | "Backup checked and saved: may.pemb, 3,120 entries" | Password under 12 characters or not matching |
| Restore | "Restored 3,120 entries from may.pemb. Your previous ledger was kept as ledger-before-restore.db" | See failure modes |
| Save report | "Saved report for May 2026" | Folder not writable |

**Amount input:** optional minus, digits, `.` as the decimal mark, optional commas in groups of three or in the Indian pattern (`1,00,000`). `1,23` is refused, not guessed. At most 100 splits per entry.

**Finished look**
- ttk `clam` with our own palette. Light or dark follows the system at start and can be switched in View. Amounts are right-aligned, and a minus sign, never colour alone, marks a negative.
- Windows: system DPI awareness is set before Tk loads, and all sizes derive from Tk's scale. On a second monitor with another scale Windows stretches the window, which looks soft. This is a stated limit.
- Tab order follows reading order, focus is visible, Enter confirms, Esc cancels, and menus show shortcuts (Ctrl, or Cmd on Mac). Empty lists say what to do first.
- An unexpected error shows plain words and a 6-character code that is also in the log.

### Import and the duplicate rule

The user picks the account and file, then confirms columns, date format and decimal mark once per account. Nothing is guessed silently: the preview writes dates in words, so 03/04 read the wrong way round is visible. New rows go to "Uncategorised spending" or "Uncategorised income" unless the user sets a category in the preview.

Each observed bank row has a persistent **identity** and, for referenced rows, a separate **revision key**. All hashes use length-prefixed fields so they cannot run together; normalised text is NFKC, case folded, with spaces collapsed and digits kept. `import_row` keeps the first-seen file and line even when the same row occurs in later files.

- **The file has a bank reference:** `identity_key = SHA256("ref", reference)`. The revision `key = SHA256("ref-revision", reference, normalised date, amount, normalised bank text)`, and `payload_sha256` fingerprints the same revision payload. A revision to a referenced bank row therefore creates a new, undecided revision without overwriting the old row or its history.
- **Otherwise:** the base fingerprint is date, amount and normalised bank text. `identity_key = SHA256("row", base fingerprint, n)` and `key = identity_key`, where the row is the n-th identical one in this file, starting at 1. A forced re-add uses the lowest positive n not already present for that base fingerprint in the account.
- **Linkage:** `import_link` joins an observed row to a transaction. Deleting the transaction sets only `txn_id` to NULL; it never deletes the observed row or linkage. One observed bank row may have several deliberate transaction links. Add and Link create a link and set `LINKED`; Leave out records `LEFT_OUT`. All three decisions persist, so reimporting the same revised file adds nothing and asks nothing again.

| Status | Rule | Default |
|---|---|---|
| New | Key not known | Add |
| Already imported | Key known, including rows whose entry was later edited or deleted | Leave out; the user may explicitly force a re-add |
| Reference changed | Same `identity_key` with an unseen revision key because date, amount or text changed | User must choose Add, Link or Leave out |
| Possible match | Same account and amount, within 3 days (Friday to Monday), and the ledger entry is either not from an import, or came from an import but is missing from this file although its date is inside the file's range | User must decide: link or add. "Link all" is offered |
| Unreadable | Bad date or amount, zero amount, wrong number of columns | Blocks until the user ticks "Leave out n rows" |

- **Forced re-add:** for a referenced revision, this adds another `import_link` to the same `import_row`; it never rewrites the revision or its first-seen data. Without a reference, it creates the next-free-n identity and then its link. Reimport after either action adds 0.
- **Why count identical rows?** With plain hashing, the second of two equal coffees vanishes. With no hashing, a second import doubles everything. Counting means a file with n copies adds only what the ledger lacks.
- **Known weakness:** if one file ends midway through a day and the next holds only the rest of that day, a second identical purchase looks already imported. It is listed as such, and the user can force its re-add.
- Linking keeps the user's date and categories and creates an `import_link`. Pairs are formed by nearest date, then lowest number; each entry is used once during that automatic pairing pass. Existing imported, edited or deleted rows never return automatically.
- Compared with others: Actual Budget matches CSV rows on nearby date, equal amount and similar payee, and merges by itself [S4]. This app never merges without being told.

| Test | Must hold |
|---|---|
| D1 | Same file twice: second run adds 0 |
| D2 | Overlapping files, in either order: same final ledger |
| D3 | Two identical rows: both added; again: 0 |
| D4 | One copy in file A, two in file B: total 2 |
| D5 | Imported entry re-dated, re-categorised or deleted: not added again |
| D6 | A typed entry 3 days away is offered for linking; 4 days away is not |
| D7 | The bank rewrites a description: possible match, not a silent second entry |
| D8 | Same row in two accounts: both kept |
| D9 | **Control:** with n removed from the key, D3 must fail |
| D10 | Force re-add of a referenced revision: a second link and transaction appear; the next import adds 0 |
| D11 | Force re-add without a reference: the next free n is used; the next import adds 0 |
| D12 | A bank-revised referenced row, before or after the original file: Add, Link and Leave out each persist, and reimporting either file adds 0 and asks no decided question again |
| D13 | Delete a transaction after forced linking: observed rows and NULL links remain; reimport adds 0 |
| D14 | Ordinary same-file and overlapping-file imports after Add, Link and Leave out remain idempotent, while one observed row can deliberately link to more than one transaction |

### Recurrence

- Occurrence k is always computed from the anchor: anchor + k x every. For months and years the day is cut to the month's last day. 31 January gives 28 or 29 February, then 31 March. 29 February yearly gives 28 February in common years and 29 in leap years.
- "Last day of the month" is a separate choice, because an anchor of 30 April could mean either.
- Dates are calendar dates, so daylight saving cannot move them. "Today" is the computer's local date, read in one place.
- `(rule, k)` is the primary key, so flying west, or setting the clock back, cannot post k twice. Deleting a posted entry does not bring it back.
- Entries fall due but are not posted by themselves: at start the app shows a list to post or skip. A wrong clock therefore cannot fill the ledger. At most 500 are listed at a time, with a note if there are more.
- Changing amounts affects unposted occurrences only. Changing the schedule ends the rule and starts a new one in the same transaction, so k is never renumbered.
- Tests: every anchor day 28 to 31 over 48 months; both leap rules; the year 2100; local dates at UTC+14 and UTC-11 for one instant; clock set back.

### Budget rollover

A budget row applies from its month until a later row replaces it. The paired NULLs are an explicit **unbudgeted tombstone**, not a zero budget: a zero amount is a real budget with no spending allowance. For a first-ever "this month only" budget, the action writes the chosen amount and mode for this month and a tombstone for next month. If an earlier effective budget exists, "this month only" instead restores that earlier amount and mode next month. For category c and an explicitly budgeted month m:

- spent(m) = sum of the category's splits dated in m; refunds reduce it
- available(m) = carry(m) + budget(m) - spent(m)
- carry(m+1) = 0 for NONE; max(0, available(m)) for SURPLUS; available(m) for ALL, using the mode in force in month m
- carry is 0 in the first month with a budget; earlier spending is ignored
- an unbudgeted month has no available or carry figure, breaks the rollover series, and contributes nothing to a later carry; the next explicitly budgeted month starts with carry 0

| Budget 100 per month, spent 80, 150, 60 | Available |
|---|---|
| NONE | 20, -50, 40 |
| SURPLUS | 20, -30, 40 |
| ALL | 20, -30, 10 |

**Independent check:** with S(n) = the sum of budget - spent over n consecutive explicitly budgeted months and S(0) = 0, ALL gives available(n) = S(n), and SURPLUS gives carry(n+1) = S(n) - min of S(0..n). The tests compare the loop with these closed forms. Carries are never stored, so correcting an old entry corrects every later month. Seeded cases cover a first-ever temporary budget and its tombstone, an unbudgeted gap and restart, zero versus NULL, restoration of a prior amount and mode after a temporary override, and carry reset after every mode.

### Backup format, version 1 (`.pemb`)

| Header field, big-endian | Bytes |
|---|---|
| Magic `PEMBAK01` | 8 |
| Key derivation id = 1 (Argon2id 1.3), then three zero bytes | 4 |
| Passes, u32 = 3 | 4 |
| Memory in bytes, u64 = 268,435,456 | 8 |
| Random salt | 16 |
| secretstream header | 24 |
| Plain chunk size, u32 = 65,536 | 4 |

- After these 68 bytes come frames of up to 65,536 plain bytes plus 17 bytes of overhead, encrypted with libsodium's XChaCha20-Poly1305 secretstream. The whole header is the additional data of every frame. The last frame carries the FINAL tag; a missing FINAL or any byte after it is an error. secretstream detects removed, reordered, repeated and changed frames [S5].
- Key: 32 bytes from Argon2id over the password (NFC, UTF-8). 256 MiB and 3 passes is libsodium's "moderate" setting [S6], more memory than RFC 9106's 64 MiB option with the same passes [S7]. The time is measured in slice 6 at 64, 256 and 1,024 MiB.
- The reader accepts 1 to 10 passes, 64 MiB to 1 GiB and the exact chunk size, and checks these before allocating. A hostile header cannot demand unlimited memory.
- **Write:** serialise the database to memory (no plain temporary file), encrypt to `name.pemb.part`, flush to disk, read it back, decrypt and compare, then rename over the target. An older backup is replaced only after the new one has been checked.
- **Read:** decrypt every frame to memory and see FINAL before using anything; then check `application_id`, version, schema text and the book check in memory.
- **Restore:** save the current ledger as `ledger-before-restore.db`, then copy the restored database into the live one with SQLite's backup API, which writes inside one transaction on the destination [S8]. A kill leaves the old or the new ledger, never a mix (K4).
- Python cannot reliably wipe a password from memory. It is never stored or logged.

### Monthly report

Income, spending and net; spending by category with budget, carry and available; each account's balance at the start and end of the month; two charts (spending by category, 12 months of income and spending). "Save report" writes one HTML file with embedded images, all text escaped. It is not encrypted, and the save dialog says so. Category names are drawn literally, so a `$` cannot start matplotlib's formula mode (`test_report.py`).

For month `[first,last]`, `start` is immediately before `first`, so it excludes every split dated on or after `first`; `end` includes every split through `last`. All sums use signed minor-unit splits:

- `Own(t) = sum(ASSET and LIABILITY splits through t)` over **every** such account, including archived and system accounts.
- `income = -sum(INCOME splits dated in the month)`.
- `spending = sum(EXPENSE splits dated in the month)`.
- `equity_flow = -sum(EQUITY splits dated in the month)`.
- The report must satisfy exactly `Own(end) - Own(start) = income - spending + equity_flow`.

Pre-period openings affect only `Own(start)` and never appear again on the right-hand side. In-period openings and capital corrections appear through `equity_flow`. Transfers between own accounts cancel in `Own`; an expense refund is a negative EXPENSE split and reduces spending; equity transfers are not income. The seeded report tests include pre-period and in-period openings, transactions on the first and last day, archived and system accounts, transfers in both directions, refunds, equity corrections and an empty month.

## Concurrency and consistency

- One connection on one thread, so writes run in order. Each action is one `BEGIN IMMEDIATE` transaction through `db.tx`. The success message is sent only after COMMIT returns.
- `journal_mode=DELETE` with `synchronous=EXTRA`, which SQLite documents as fully ACID in rollback mode [S9], plus `fullfsync=ON` on Mac, `foreign_keys=ON` and `trusted_schema=OFF`. `test_db.py` reads each setting back, because SQLite ignores misspelt ones silently.
- At rest there is one data file. A `-journal` file exists only during a write. After a crash it must stay beside the ledger, and the README says so.
- A second copy of the app is refused by an operating system lock on an empty `ledger.db.lock`, which the system releases if the process dies. Other SQLite tools are handled by a 2 s busy timeout.
- Buttons that write are disabled until their job answers, so a double click saves once (`test_feedback.py`).

| Wait | Limit | Then |
|---|---|---|
| Database locked by another tool | 2 s | "Another program is using the ledger", nothing saved |
| CSV or backup file makes no progress | 30 s | Gives up, ledger untouched, window usable |
| Renaming a file held by a virus scanner | 5 tries in 2 s | Error; the `.part` file is removed |
| Closing during a job | 10 s, with "Finishing" shown | The process ends; the journal protects the ledger |
| Reading the system theme | 2 s | Light |

## Failure modes

| Failure | Detection | Behaviour | Test |
|---|---|---|---|
| Killed while saving | Hot journal at next start | SQLite rolls back; confirmed work is present | K1 to K3 |
| Disk full or read-only | SQLite or OS error | Rolled back, plain message, app continues | `test_db.py`, `max_page_count` and a read-only file |
| Damaged ledger | `quick_check` at start | Not opened or changed; offers restore into a new file | `test_db.py` |
| Newer version, or not our file | `user_version`, `application_id` | Refused, untouched | `test_db.py` |
| Second copy | OS lock | "Already open", exit 1 | `test_smoke.py` |
| Wrong password | First frame fails | "Wrong password, or the file is damaged". The two cannot be told apart | `test_backup.py` |
| Backup damaged further on | A later frame fails | "The file is damaged" | `test_backup.py` |
| Not enough memory for the key | Allocation error | Says so, nothing written | `test_backup.py`, injected |
| Backup drive removed or stalled | OS error, 30 s limit | The old backup is still there | `test_timeouts.py`, blocking file object |
| CSV in the wrong encoding | Strict decoding | Names the line, offers the other encoding | `test_import.py` |
| Unexpected error in any handler | Tk and thread exception hooks | Message with code, rolled back, logged | `test_lock_logging.py` |
| Runtime download, integrity check or probe fails | `setup` names the missing or corrupt artifact, bad hash, unsafe archive member or failed CPython/Tcl/Tk/SQLite probe | Nothing is installed into the target location; staging is removed, exit 1 | `test_setup_scripts.py` with fake downloads, archives and probes |

**Crash tests.** The parent starts the app's own write path in a child process, which prints an entry number only after COMMIT returns, then kills it. Checks run twice: after the kill, and again after a full relaunch and clean exit.

| ID | Test | Must hold |
|---|---|---|
| K1 | 50 kills at seeded random moments during saves | Every printed entry is present; book check passes |
| K2 | Kill in the middle of a large import, after pages reached the file | The `-journal` exists before relaunch, so recovery really ran; none of the import is present |
| K3 | Kill after COMMIT, before the message; then import the file again | Adds 0 |
| K4 | Kill during restore | All old or all new, by content hash |
| K5 | **Control:** K2 with `journal_mode=OFF` | Must fail, or the harness proves nothing |

Killing a process is tested. Power loss is not, and no document may claim it.

## Security and privacy

- The application has no network code, accounts or telemetry. The sole exception is the explicit `setup` command's runtime and wheel downloads; `setup offline`, `run`, verification and every application workflow make no network connection. R15 still runs the application with sockets blocked.
- Bound parameters only, HTML escaped in the report, CSV parsed as text. The app opens no image files.
- `.runtime/app.log`, 1 MB x 3 files, holds: time, action, duration, row counts, result, exception type, SQLite error name and code location. It never holds exception messages, because those can quote data.
- `.runtime` is git-ignored. Sample data is synthetic.
- The safety copy after a restore and saved reports are as readable as the ledger itself. One safety copy is kept, and File > Delete safety copy removes it.

## Profiles

One profile, with no Docker. `run full` says that this app has only one profile and exits 1.

**Cost in realism:** statements are synthetic, so real banks' CSV quirks are only imitated; one user, one computer, no bank feed.

**Scripts** (Windows `.bat` with PowerShell, macOS `.sh`; equivalent behaviour)

| Command | Does |
|---|---|
| `setup` | Uses ADR 7's pinned runtime, not installed-Python discovery. Downloads each required artifact once with OS tools, verifies its hard-coded SHA-256 before extraction or use, creates `.venv` from the bundled interpreter, installs only hash-locked cached wheels, creates the sample ledger and starts Tk once. Rebuilds a `.venv` copied from another folder. Never touches `ledger.db` |
| `setup offline` | Performs the same setup without network access from an already verified runtime and populated wheel cache; every missing or corrupt artifact fails by name |
| `run` | Opens `.runtime/ledger.db`. If there is none, offers "Start my ledger" or "Look around with sample data". A new personal ledger then asks for its single currency. `run sample` goes straight to the USD sample, which shows a banner |
| `verify fast` | ruff, mypy, unit tests, under 60 s |
| `verify full` | Adds crash, window, timeout, script and smoke tests. A missing display is a failure, not a skip |

Targets are `windows-x64`, `macos-x64` (Intel) and `macos-arm64` (Apple Silicon). Source-controlled `runtime.<target>.manifest` and `requirements.<target>.lock` name every exact download URL, filename and SHA-256; all three lockfiles cover the complete 26-package runtime and development set below, including transitive dependencies. The macOS wheels were selected from versioned PyPI metadata and their downloaded bytes matched the recorded hashes; this is artifact validation, not macOS runtime verification. All three target lockfiles have executed OSV audits, each covering 26 exact pins and retaining one Pillow finding. Mac application runtime remains **NOT RUN**.

- Windows uses PowerShell for download and hash checks; macOS uses `curl` and `shasum`. Archive extraction rejects absolute paths, parent traversal, and links or other members that could escape staging. Extraction goes to a fresh staging directory, whose contents are probed before an atomic rename to `.tools/python-3.14/<target>`; an already verified installation is reused.
- Wheels are cached per target under `.tools/cache/wheels/<target>`. Installation uses the bundled interpreter with `--no-index --find-links .tools/cache/wheels/<target> --require-hashes -r requirements.<target>.lock`. A copied project path never relies on absolute paths embedded in an old `.venv`: setup recreates that environment.
- A populated runtime and wheel cache supports `setup offline` and all normal `run` flows with no network. Setup records probes of the actual CPython, Tcl/Tk and SQLite versions; the expected versions are below, but a probe result is never replaced by a manifest assertion.
- `PEM_DATA_DIR` moves the data folder.

## Data plan

Our own generator, seed `20170102`, no external data or license: invented merchants, 4 accounts, 18 categories, 12 months ending on the setup date, 3 recurring rules, budgets in all three modes, two identical purchases on one day. Three sample statements: clean, overlapping, and with errors. Tests use a fixed date. The benchmark ledger has 100,000 entries and about 250,000 splits over 10 years.

## Performance targets

Windows 11, i5-12500T, 16 GB RAM, **always on the 100,000-entry ledger**. These are targets, not results. Every timed workload records p50, p95 and p99, plus max where stated; `BENCHMARK.md`, not an unmeasured status claim, holds the evidence.

| Workload | Target statistic | Target |
|---|---|---|
| Save one split entry, including the disk flush | p95, n=500 | < 100 ms |
| Open a register, first 200 rows with running balance | p95, n=100 | < 200 ms |
| Budget screen, 40 categories with 10 years of carry | p95, n=100 | < 300 ms |
| Monthly report with charts | p95, n=100 | < 1.5 s |
| Import 5,000 rows, half already present | p95, n=100 | < 5 s |
| Import 1 row | p95, n=500 | < 200 ms, showing that it does not read the whole ledger |
| Back up with check | p95, n=100 | < 6 s |
| Restore | p95, n=100 | < 6 s |
| Longest window freeze during at least 10 import and 10 backup runs | max over every run | < 100 ms |
| Main-thread heartbeat during those import and backup runs | p50/p95/p99 recorded; longest-gap target above | 20 ms heartbeat, no unlimited wait |
| `run` to a usable window | p95, n=100 | < 3 s |
| Argon2id, 3 passes, 64 MiB | p95, n=20 | < 1 s |
| Argon2id, 3 passes, 256 MiB | p95, n=20 | < 4 s |
| Argon2id, 3 passes, 1,024 MiB | p95, n=20 | < 16 s |

`BENCHMARK.md` records the release commit and date, hardware and operating system, exact CPython/runtime, commands, sample counts, every raw observation, the nearest-rank percentile method, p50/p95/p99 and applicable maxima, and PASS/FAIL against each target. Every gap needs an explanation and remediation; no target miss may be silently waived. The window test reports heartbeat p50/p95/p99 separately from the longest freeze.

## Decisions

| ADR | Options | Decision and consequence |
|---|---|---|
| 1. Ledger model | Entry with category lines; double entry | **Double entry, shown as accounts and categories.** One rule (sum is zero) covers splits, transfers and opening balances, and supports the exact R11 reconciliation. The SQL is less obvious to a newcomer |
| 2. Split rule | App code only; trigger on a "finished" flag; deferred foreign key | **Deferred foreign key.** Checked at COMMIT with no step to forget. Unusual, so the schema file explains it |
| 3. Journal | WAL; rollback journal | **Rollback with EXTRA.** One file at rest, as approved. WAL keeps extra files that must travel with the database, and its strength, readers beside a writer, is unused here |
| 4. Encryption | `cryptography`; PyNaCl; standard library | **PyNaCl.** Has Argon2id and an authenticated stream. `cryptography` dropped Intel Mac wheels in 49.0.0 [S10]; PyNaCl ships universal ones. The standard library has no authenticated cipher |
| 5. Charts | TkAgg canvas; Agg image | **Agg image.** I found no statement that matplotlib's Tk backend supports Tk 9. An image avoids the question; the cost is no zooming |
| 6. Import matching | Automatic fuzzy merge; exact key plus questions | **Exact key plus questions.** More clicks on a first import, no silent merges |
| 7. Python for this PC | python.org installer; install manager; uv; python-build-standalone archive | **python-build-standalone archive** in the harness `.tools/python-3.14`. No admin rights, no registry entries, includes Tcl/Tk. The python.org installer also includes Tk and works per user, but is deprecated and ends before 3.16 [S11]. uv installs the same builds but adds a tool. The embeddable package has no Tk [S11] |

**Python downloads for this PC:** release `20261215`, using only these `install_only` archives and the release `SHA256SUMS` [S12]:

- Windows x64: `cpython-3.14.11+20261215-x86_64-pc-windows-msvc-install_only.tar.gz`, SHA-256 `39653187e85c3a2adb2367e20129da5f8a643625ff2d4b39296d865d9ce088e9`.
- Intel Mac: `cpython-3.14.11+20261215-x86_64-apple-darwin-install_only.tar.gz`, SHA-256 `addf05290dabf0e21a07d7e623529e5beda6df65d1e7b8d3118a04e5862be4c4`.
- Apple Silicon: `cpython-3.14.11+20261215-aarch64-apple-darwin-install_only.tar.gz`, SHA-256 `1484d8e95022ead98930a7adb668a33f318c23e99ac148b416d8b9c31f37fcd9`.

Each URL is `https://github.com/astral-sh/python-build-standalone/releases/download/20261215/<filename>`. The pinned build recipe supplies CPython 3.14.11 and SQLite 3.55.0, with Tcl/Tk 9.0.4 on Windows and 9.0.5 on macOS [S13]; setup still records the actual probe results.

**Assumptions settled without asking:** one currency per ledger; flat categories; recurring entries wait for a click; a 3-day matching window; 12-character minimum password; the report is saved as HTML; the ledger lives in the app's `.runtime` folder; Python 3.14 rather than 3.15, as the more settled branch.

## Slices

- [x] 1. Tracer: all six scripts, pinned-runtime hashes and probes, create a ledger, one account, save a split entry, see it with its message, restart and see it again. Proves Tk 9 inside a `.venv`, an Agg image in the window, and the commit-time split rule (R2)
- [x] 2. Ledger core: accounts, categories, transfers, edit, delete, paged register, themes, keyboard, scaling, logging, K1, second copy
- [x] 3. Import: profiles, preview, D1 to D14, K2, K3, K5
- [x] 4. Recurring entries, and budgets with rollover
- [x] 5. Monthly report and charts
- [x] 6. Backup and restore, K4, key derivation timings
- [x] 7. Benchmarks on the populated ledger, README with screenshots in both themes, copy-to-new-path check, comparison with GnuCash and Actual Budget

If slice 1 shows that the deferred key does not hold, stop and return to ADR 2.

Mac is "not runtime-verified" until the app has run on one.

### Release gate

No gate item is complete or claimed by this specification. Release requires evidence, at the exact release commit, for every item below:

1. Clean online setup with downloaded-artifact hash evidence; clean offline setup from populated runtime and wheel caches; then `verify fast` and `verify full` PASS.
2. Copied-path startup from a path containing both spaces and non-ASCII characters, rebuilding `.venv` without absolute-path dependence.
3. An offline end-to-end run covering entry, import and reimport, recurring, budget, report, backup, restore and restart.
4. An evidence matrix mapping R1 to R15 to their tests and logs, with no skipped display or runtime check presented as a pass.
5. `BENCHMARK.md` complete against every target, including disclosed gaps and remediation.
6. An independent FAANG review explicitly marked **PASS** at the release commit.
7. A dated README with limitations, a Windows/Intel Mac/Apple Silicon support and runtime-verification matrix, complete third-party notices and source offers. Mac remains "not runtime-verified" until the corresponding run exists.
8. Actual vulnerability-audit output for each complete target lockfile, plus truthful `PORTFOLIO.md` and `Gotchas.md` entries. The 2026-12-27 source-set check below is not a substitute.

## Versions and sources

Versions and licenses were checked against primary metadata on 2026-12-27. "No upstream EOL date found" means that no end date was found in the package metadata; it does **not** mean support is guaranteed. The exact initial runtime-plus-development source set is below. All three target lockfiles now pin and hash this complete 26-package set, including transitive dependencies. The lockfile presence and artifact-hash checks do not replace target vulnerability audits or runtime verification.

| Runtime component | Version | License | Support evidence |
|---|---|---|---|
| CPython | 3.14.11, released 2026-12-08 | PSF-2.0 | Supported until October 2030: [versions](https://devguide.python.org/versions/), [release](https://www.python.org/downloads/release/python-31411/) |
| python-build-standalone recipe | 20261215 | MPL-2.0 for the build recipe; the redistributed runtime carries its own collected third-party notices | Rolling releases; no dated EOL guarantee: [release](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215), [recipe license](https://raw.githubusercontent.com/astral-sh/python-build-standalone/20261215/LICENSE) |
| SQLite bundled by the runtime | 3.55.0 | Public domain | No dated EOL policy asserted: [copyright](https://www.sqlite.org/copyright.html), [news](https://www.sqlite.org/news.html) |
| Tcl/Tk bundled by the runtime | Windows 9.0.4; macOS 9.0.5 | BSD-style Tcl license | No binding dated EOL asserted; the release calendar is explicitly a draft: [license](https://www.tcl.tk/software/tcltk/license.html), [TIP 713](https://core.tcl-lang.org/tips/doc/main/tip/713.md) |
| libsodium bundled by PyNaCl | 1.0.20-stable, 2025-12-31 build | ISC | Maintained stable branches rather than a dated EOL policy: [installation](https://doc.libsodium.org/installation), [license](https://raw.githubusercontent.com/jedisct1/libsodium/1.0.20-RELEASE/LICENSE), [PyNaCl changelog](https://raw.githubusercontent.com/pyca/pynacl/1.6.2/CHANGELOG.rst) |

| Package | Exact version | Role | License |
|---|---|---|---|
| matplotlib | 3.11.2 | Runtime direct | PSF-based |
| PyNaCl | 1.6.2 | Runtime direct | Apache-2.0 |
| contourpy | 1.4.0 | Runtime transitive | BSD-3-Clause |
| cycler | 0.12.1 | Runtime transitive | BSD-3-Clause |
| fonttools | 4.69.1 | Runtime transitive | MIT |
| kiwisolver | 1.5.1 | Runtime transitive | BSD-3-Clause |
| numpy | 2.5.5 | Runtime transitive | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| packaging | 26.4 | Runtime transitive; shared with development | Apache-2.0 OR BSD-2-Clause |
| Pillow | 13.0.0 | Runtime transitive | MIT-CMU |
| pyparsing | 3.3.4 | Runtime transitive | MIT |
| python-dateutil | 4.0.0 | Runtime transitive | BSD-3-Clause |
| tzdata | 2026.6 | Runtime transitive | Apache-2.0 |
| cffi | 2.1.1 | Runtime transitive | MIT-0 |
| pycparser | 3.12 | Runtime transitive | BSD-3-Clause |
| pytest | 9.2.0 | Development | MIT |
| ruff | 0.17.8 | Development | MIT |
| mypy | 2.5.0 | Development | MIT |
| ast-serialize | 0.13.1 | Development | MIT |
| colorama | 0.4.6 | Development, Windows | BSD |
| iniconfig | 2.3.1 | Development | MIT |
| librt | 0.17.0 | Development | MIT |
| mypy-extensions | 1.2.0 | Development | MIT |
| pathspec | 1.1.1 | Development | MPL-2.0 |
| pluggy | 1.7.0 | Development | MIT |
| Pygments | 2.21.1 | Development | BSD-2-Clause |
| typing-extensions | 4.16.0 | Development | PSF-2.0 |

Package versions and licenses come from the versioned PyPI JSON at `https://pypi.org/pypi/<package>/<version>/json`; no upstream EOL date was found in those package metadata. Matplotlib's separate [dependency support policy](https://matplotlib.org/stable/devel/min_dep_policy.html) guides dependency floor updates, not a promise that this application is supported.

**Known vulnerabilities, OSV.dev, 2026-12-27.** An actual `/v1/querybatch` request queried every exact package/version above. Every pin returned no OSV match except `pillow==13.0.0`, which returned [GHSA-rr9w-vmjp-9cg9](https://osv.dev/vulnerability/GHSA-rr9w-vmjp-9cg9), an ImageMath divide/modulo crash. This app never opens images or calls ImageMath, so the affected path is unreachable in the specified application; the finding is retained rather than hidden. No fixed Pillow release was available on 2026-12-27; 13.1.0 was planned, not available. PyNaCl 1.6.2 is the fixed version for [GHSA-mrfv-m5wm-5w6w](https://osv.dev/vulnerability/GHSA-mrfv-m5wm-5w6w), resolving CVE-2025-69277 through its bundled libsodium. This was a **source-set check, not a lockfile scan**. Separate executed OSV audits for all three actual target lockfiles are now retained in `audits/`; each queried 26 exact pins and retained the same single Pillow finding. These dependency audits do not establish Mac application runtime verification, which remains **NOT RUN**.

Behaviour sources:
- [S1] [Tk changes: 9.1 adds accessibility and screen-reader support](https://raw.githubusercontent.com/tcltk/tk/main/changes.md)
- [S2] [SQLite CREATE TABLE](https://www.sqlite.org/lang_createtable.html), [STRICT tables](https://www.sqlite.org/stricttables.html)
- [S3] [SQLite foreign keys](https://www.sqlite.org/foreignkeys.html)
- [S4] [Actual Budget importing](https://actualbudget.org/docs/transactions/importing/), [its rollover](https://actualbudget.org/docs/budgeting/)
- [S5] [libsodium secretstream](https://doc.libsodium.org/secret-key_cryptography/secretstream)
- [S6] [libsodium Argon2id constants](https://raw.githubusercontent.com/jedisct1/libsodium/1.0.20-RELEASE/src/libsodium/include/sodium/crypto_pwhash_argon2id.h)
- [S7] [RFC 9106, section 4](https://www.rfc-editor.org/rfc/rfc9106.html)
- [S8] [SQLite backup API](https://www.sqlite.org/c3ref/backup_finish.html)
- [S9] [SQLite pragmas](https://www.sqlite.org/pragma.html), [WAL](https://www.sqlite.org/wal.html)
- [S10] [cryptography changelog](https://cryptography.io/en/latest/changelog/)
- [S11] [Python on Windows](https://docs.python.org/3.14/using/windows.html)
- [S12] [SHA256SUMS](https://github.com/astral-sh/python-build-standalone/releases/download/20261215/SHA256SUMS)
- [S13] [Pinned 20261215 build inputs](https://raw.githubusercontent.com/astral-sh/python-build-standalone/20261215/pythonbuild/downloads.json)
- Currency decimals: [Adyen](https://docs.adyen.com/development-resources/currency-codes), a secondary source for ISO 4217
