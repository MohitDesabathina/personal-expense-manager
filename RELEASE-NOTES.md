# Personal Expense Manager — staged release notes

**Implementation period:** December 2026  
**Evidence reviewed:** 29 December 2026  
**Release state:** **IN PROGRESS — no final release or release sign-off**

These notes describe the current working tree and the evidence that remains before an actual release can be named. They do not introduce a version number, claim complete R1–R15 compliance, or convert working-tree measurements into release approval. The earlier documentation pass reviewed recorded evidence and source/scripts without rerunning them. The subsequent product/package slice added and ran focused demo, startup-currency, row/feedback, package, offline-end-to-end, and fake-cache setup checks; final gate commands and counts are recorded in `STATUS.md`.

## Implemented in the current working tree

- Exact integer-minor-unit double-entry accounting, STRICT SQLite storage, commit-time balanced-split enforcement, accounts/categories, general split entries, transfers, editing, deletion, paged registers, and named post-commit workflow feedback.
- Transactional CSV imports with persistent profiles, explicit preview decisions, line-specific validation, durable observation/revision history, D1–D14 duplicate handling, forced re-adds, and no silent fuzzy merge.
- Anchored recurring schedules with manual post/skip and durable occurrence history; NONE/SURPLUS/ALL budget rollover, temporary budgets, and unbudgeted tombstones.
- Exact monthly reporting, Own reconciliation, two Agg charts, and escaped self-contained HTML export.
- Version 1 Argon2id/XChaCha20-Poly1305 `.pemb` backups, checked replacement, validated restore, safety-copy handling, and K4 restore process-kill coverage.
- Pinned Windows runtime setup, hash-locked wheel installation, online/offline setup, and populated-ledger query optimisations.
- Deterministic rich synthetic USD demo, explicit new-ledger currency selection, and existing-ledger currency preservation.
- Complete hash-locked Windows, Intel Mac, and Apple Silicon requirement files; macOS artifacts were downloaded and hash/tag checked. All three targets have executed OSV audits with one retained Pillow finding; macOS remains not runtime-verified.
- Deterministic `dist/personal-expense-manager.zip` containing source, tests, documents, locks/manifests, audit evidence, notices, and licenses without runtime or personal data.
- Windows real-Tk workflows, process-kill tests K1–K5, packaged socket-blocked smoke, and the benchmark snapshot recorded in `BENCHMARK.md`.
- Recaptured `docs/screenshot-light.png` and `docs/screenshot-dark.png`, visually approved by the orchestrator after the dynamic-theme correction; populated benchmarks, copied-path evidence, and `FEATURE-COMPARISON.md` complete SPEC slice 7's implementation items.

## Current verification snapshot

| Check | Recorded result | Qualification |
|---|---|---|
| Windows runtime probe | PASS: CPython 3.14.11, SQLite 3.55.0, Tk 9.0.4 | Windows only. |
| Online and offline `setup.bat` | PASS with artifact hashes, fresh `.venv`, and Tk/Agg smoke | Must be repeated cleanly at the release commit. |
| `verify.bat fast` | PASS three consecutive times: Ruff, mypy on 28 source files, **84 tests and 30,345 subtests**; complete wall times **39.857 s**, **40.747 s**, **38.050 s**; pytest phases **37.51 s**, **38.32 s**, **35.70 s** | Every complete invocation is strictly below 60 s with at least 19.253 s margin. Earlier misses and baseline runs remain disclosed in `STATUS.md`. |
| `verify.bat full` | PASS: **133 total tests** (84 fast + 49 full-only); **277.299 s** overall; embedded fast pytest **43.65 s** | `.runtime/verify-full-timing-final.log`; working-tree evidence, not clean-release or independent sign-off. |
| K1–K5 | PASS as recorded in `STATUS.md` | Process kills only; **power loss not tested**. |
| Packaged smoke and offline end-to-end | PASS with sockets blocked: rich sample persistence; typed entry, import/reimport, budget, recurring post/skip, charted HTML report, encrypted backup/restore, safety copy, book checks, and restart | Fresh `.venv` and copied path containing spaces and non-ASCII characters; Windows working-tree evidence, not release sign-off. |
| Package reproducibility | PASS: two consecutive builds byte-identical; required members and exclusions checked | Output is `dist/personal-expense-manager.zip`. |
| macOS lockfiles/setup script checks | PASS: 26 pins per target, genuine PyPI downloads/hash checks, compatible wheel tags, fake-cache offline success and named failure paths | Artifact/static/fake-cache evidence only; no Mac runtime execution. Both target OSV audits executed with one retained Pillow finding each. |
| Populated-ledger performance | Every target PASS in the 28 December 2026 snapshot | Base `d04520c` plus uncommitted changes; rerun against the exact clean release tree. Earlier heartbeat failures remain disclosed. |
| Intel Mac / Apple Silicon | **APPLICATION NOT RUN** | Complete target lockfiles, downloaded-artifact hash evidence, and target OSV audits exist; no runtime verification. |

## R1–R15 evidence still required

Every requirement needs an explicit mapping from the approved requirement to the actual test names, retained logs, environment, and **exact release commit**. A green aggregate suite is not a substitute for that matrix. The table separates existing working-tree evidence from specific remaining work; it is not an R1–R15 PASS declaration.

| Requirement | Current recorded evidence | Remaining release work |
|---|---|---|
| **R1 — exact money** | `test_money.py` covers 0/2/3-decimal currencies, 10,000 seeded round trips, malformed/excess decimal refusal, and the forbidden float/REAL/round source scan. It passed in the current fast suite. | Attach the release-run output and source-scan result to the evidence matrix. |
| **R2 — SQLite split invariant** | `test_invariants.py` exercises raw-SQL missing, single, unbalanced, changed, deleted, and moved splits plus the dropped-trigger control. | Retain release-run results, including the control proving that the book check can fail. |
| **R3 — distinguishable, named rows** | `test_rows.py` proves two identical purchases remain distinct by transaction ID/message and covers register, import-preview, account/category, recurring/due, budget, and report row identity. | Attach the release-run output and actual test node IDs to the evidence matrix. |
| **R4 — one named confirmation per write** | `test_feedback.py` walks ledger write actions and named messages, verifies worker responses follow commit, checks exactly-once UI dispatch, and exercises named file-action feedback/pending-control restoration in real Tk. Named recurring skips are also covered. | Attach the release-run all-write matrix and actual test node IDs; do not generalise this to release sign-off without the retained matrix. |
| **R5 — durable import decisions** | D1–D14 passed in 23 import service tests, including overlaps, genuine duplicates, referenced revisions, forced re-adds, deleted links, both revision orders, and subsequent idempotent imports. | Rerun D1–D14 and the real Tk workflow at the release commit and retain row-level evidence. |
| **R6 — all-or-nothing import and row errors** | Malformed CSV, wrong encoding, line/column/reason reporting, explicit unreadable-row leave-out, external-lock rollback, and injected mid-write rollback passed. | Retain release logs showing both the blocked import and the explicit leave-out path, with no partial records. |
| **R7 — recurrence without drift or reposting** | Anchor days 28–31 over 48 months, leap/year-2100 rules, UTC+14/UTC-11 calendar cases, clock reversal, restart, deletion, post/skip history, and the real planning workflow passed. | Attach release-run calendar and durable-history results; keep manual posting behavior explicit. |
| **R8 — exact rollover and tombstones** | Worked NONE/SURPLUS/ALL examples, 1,000 seeded series against closed forms, zero-versus-NULL, temporary overrides, gaps, restart, and rollback cases passed. | Retain release-run seeded results and tombstone boundary evidence. |
| **R9 — process-kill durability** | K1 passed 50 kills/confirmed entries and 100 book checks; K2 observed hot-journal import rollback; K3 reimport added zero; K4 retained all-old/all-new restore content; K5 control failed its safety precondition as required. | Repeat at the release commit and preserve logs and hashes. **Do not claim power-loss durability from these tests.** |
| **R10 — authenticated backup and safe restore** | Eleven backup service tests covered header/KDF/stream parameters, every header byte and frame corruption, drop/swap/repeat/append/truncate/FINAL cases, hostile allocation bounds, in-memory validation, rollback, and restart fidelity. Real Tk backup/restore also passed. | Retain release-run corruption matrix and untouched-ledger checks. |
| **R11 — exact monthly identity** | Six report tests included 200 seeded ledgers, opening/boundary/transfer/refund/equity/archive/empty-month cases, and escaped offline HTML; the real report workflow passed. | Attach release-run identity results and clarify any failed-export remediation evidence. |
| **R12 — private data absent from logs** | `test_lock_logging.py` and related workflow tests cover 34 successful actions and 26 induced error paths with private markers, safe structured outcomes, and metadata-only logs; passwords are absent from HTML, encrypted backups, and safe errors. | Attach the release-run all-action/all-failure matrix and actual test node IDs. |
| **R13 — responsive window and bounded waits** | Final real-Tk heartbeat passed over 10 import + 10 backup runs; `test_timeouts.py` covers deterministic stalled CSV/backup reads and writes, child termination/join and same-worker recovery, cleanup, pending-control restoration, and CPU work beyond an injected no-progress deadline. Earlier heartbeat failures remain disclosed. | Attach release-run results. Do not generalise measured import/backup responsiveness to every possible workload or platform. |
| **R14 — keyboard, contrast, and scaling** | `test_accessibility.py`, `test_ui_core.py`, and `test_theme.py` exercise real Tk key events, mnemonics, focus contrast, and all six tabs at 100%/150%/200% scale with long content. Windows-only evidence is recorded. | Retain release-run results and platform limits. **No accessibility or screen-reader certification is claimed.** Tk 9.0 remains a stated screen-reader limitation. |
| **R15 — restart persistence and no network** | `test_smoke.py` and `test_offline_e2e.py` run packaged workflows with sockets blocked. The complete offline path covers entry, import/reimport, recurring post/skip, budget, charted report/HTML export, encrypted backup/read/restore, safety copy, book checks, and restart in a fresh environment at a Unicode/spaces copied path. | Repeat from the exact release artifact and on every claimed target platform; retain logs. macOS remains NOT RUN. |

## Release gate remaining work

### 1. Clean setup and verification at the release commit

- [ ] Record a clean online Windows setup with downloaded-artifact hash evidence.
- [ ] Record a clean offline setup from populated, verified runtime and wheel caches.
- [ ] Rerun `verify fast` and `verify full`; preserve complete logs and environment details.
- [x] Bring the **complete** fast invocation strictly under 60 seconds without removing coverage: three consecutive runs passed **84 tests and 30,345 subtests**, with Ruff + mypy + pytest wall times **39.857 s**, **40.747 s**, and **38.050 s**. Pytest phases were **37.51 s**, **38.32 s**, and **35.70 s**. Earlier misses, including the 62.352 s pre-remediation run, remain historical evidence in `STATUS.md`.
- [x] Repeat this timing check against the final working tree after all hardening additions; `.runtime/verify-fast-timing-final-1.log` through `verify-fast-timing-final-3.log` retain the three consecutive results. Exact-release-commit repetition remains a separate pending clean-release gate.
- [ ] Repeat equivalent setup and verification on each platform to be claimed. No Mac result currently exists.

### 2. Copied-path startup

- [x] Working-tree packaged smoke used a copied path containing spaces and passed offline rich-sample startup/persistence checks.
- [x] Test a copied path containing **both spaces and non-ASCII characters**, create a fresh `.venv`, install only from the hash-locked offline cache, and run without dependence on the original absolute path.
- [ ] Repeat the check from a clean release artifact, not only the working tree.

### 3. Complete offline end-to-end run

- [x] Record working-tree entry creation, import and reimport, recurring post/skip, budget behavior, charted report generation/export, encrypted backup, restore, safety copy, book checks, and restart with sockets blocked.
- [x] Confirm personal and sample ledgers remain separate and the expected durable records survive.

`tests/test_offline_e2e.py` proves this sequence from the deterministic source package in a fresh environment at a copied path containing spaces and non-ASCII characters. Release-artifact repetition remains required.

### 4. Requirement evidence matrix

- [ ] Map R1–R15 to actual test node IDs and retained logs at the release commit.
- [ ] Close any remaining R14 platform/accessibility limitations rather than relabelling Windows-only checks as certification; retain the now-present R3, R4, R12, and R13 proof files in the release matrix.
- [ ] Mark missing display/runtime checks as failures or not run, never as passes.

### 5. Benchmark evidence

- [x] A populated-ledger working-tree snapshot records all raw observations, commands, sample counts, nearest-rank percentiles, maxima, and target results.
- [x] Earlier heartbeat failures and remediation are disclosed.
- [ ] Rerun every target on the actual release commit and retain the complete replacement `BENCHMARK.md` evidence.
- [x] Keep the earlier fast-suite duration misses and fixture-reuse remediation visible; do not treat benchmark PASS results as a substitute for the final gate timing.

### 6. Independent review

- [ ] Obtain an independent FAANG review explicitly marked **PASS** at the exact release commit.

No such review result is recorded.

### 7. Documentation, notices, and source offers

- [ ] Promote the staged README only after checking it against the final tree.
- [x] Supply the required light- and dark-theme screenshots: both were recaptured after the visual correction and visually approved by the orchestrator on 29 December 2026.
- [ ] Finalise the Windows/Intel Mac/Apple Silicon support and runtime-verification matrix using actual runs.
- [x] Add complete Windows-installed package notices and source offers in `THIRD-PARTY-NOTICES.md` and `licenses/`; Mac-specific bundled-artifact notice verification remains with the Mac runtime checks.
- [x] Complete the documentation-based GnuCash and Actual Budget comparison in `FEATURE-COMPARISON.md`.
- [x] Reconcile the stale demo, lockfile, proof-file, timeout, package-name/content, slice, and startup-currency statements listed below without changing independent audit evidence.

### 8. Audits and portfolio records

- [x] Audit every complete target lockfile, retaining actual OSV output and dates. Each target has 26 queried pins and one retained Pillow 13.0.0 finding; see `SECURITY-AUDIT.md` and `audits/`. Refresh if a lockfile changes.
- [ ] Update `PORTFOLIO.md` and `Gotchas.md` truthfully after the remaining checks; no completed entries are asserted here.
- [ ] Keep all unresolved vulnerabilities, unreachable-path reasoning, remediations, and residual risks visible.

## Dependency and vulnerability audit status

| Target | Lockfile state | Vulnerability audit state |
|---|---|---|
| Windows x64 | `requirements.windows-x64.lock` exists and contains the complete runtime/development set with artifact URLs and SHA-256 hashes. | **PASS as an executed OSV query, with one retained finding:** 26 exact pins queried on 28 December 2026; Pillow 13.0.0 matched GHSA-rr9w-vmjp-9cg9. Raw evidence and reachability limits are in `SECURITY-AUDIT.md` and `audits/requirements.windows-x64.osv.*`. |
| Intel macOS | `requirements.macos-x64.lock` exists with 26 exact pins, genuine artifact URLs, and SHA-256 hashes validated against downloaded wheels. | **OSV audit executed:** 26 pins, one retained Pillow finding. Application runtime NOT RUN. Evidence: `audits/requirements.macos-x64.osv.*`. |
| Apple Silicon macOS | `requirements.macos-arm64.lock` exists with 26 exact pins, genuine artifact URLs, and SHA-256 hashes validated against downloaded wheels. | **OSV audit executed:** 26 pins, one retained Pillow finding. Application runtime NOT RUN. Evidence: `audits/requirements.macos-arm64.osv.*`. |

`SPEC.md` records a **source-set** OSV `/v1/querybatch` check dated 27 December 2026. That check found no match for the listed exact pins except `pillow==13.0.0`, which matched **GHSA-rr9w-vmjp-9cg9**, an ImageMath divide/modulo crash. The specification says this application does not open images or call ImageMath and retains the finding with that reachability rationale. It also records PyNaCl 1.6.2 as the fixed version for **GHSA-mrfv-m5wm-5w6w / CVE-2025-69277**.

That historical source-set query is **not** an audit of any generated target lockfile and is not substituted for release evidence. Separate lockfile queries have now been executed and retained for all three targets. Each queried 26 exact pins and returned the same single Pillow advisory; no other queried pin returned an OSV match. These are dependency-database results, not macOS runtime evidence.

## Platform checks

| Check | Windows x64 | Intel macOS | Apple Silicon macOS |
|---|---|---|---|
| Runtime probe | PASS: CPython 3.14.11 / SQLite 3.55.0 / Tk 9.0.4 | NOT RUN | NOT RUN |
| Online setup | PASS in current status evidence | NOT RUN; lockfile present and artifact-validated | NOT RUN; lockfile present and artifact-validated |
| Offline setup from populated cache | PASS in current status evidence | NOT RUN; fake-cache script test only | NOT RUN; lockfile present and artifact-validated |
| Fast verification | PASS three consecutive complete runs: 84 tests/30,345 subtests; 39.857 s, 40.747 s, 38.050 s wall time | NOT RUN | NOT RUN |
| Full verification | PASS: 133 tests in 277.299 s | NOT RUN | NOT RUN |
| Real Tk workflows | PASS in recorded tests | NOT RUN | NOT RUN |
| Copied path with spaces | PASS | NOT RUN | NOT RUN |
| Copied path with non-ASCII characters | PASS: fresh `.venv`, offline cache, sockets blocked | NOT RUN | NOT RUN |
| Complete offline end-to-end workflow | PASS in working-tree packaged test | NOT RUN | NOT RUN |
| Populated-ledger benchmarks | PASS in non-release working-tree snapshot | NOT RUN | NOT RUN |
| Lockfile vulnerability audit | EXECUTED: 26 pins, one retained Pillow finding | EXECUTED: 26 pins, one retained Pillow finding; application NOT RUN | EXECUTED: 26 pins, one retained Pillow finding; application NOT RUN |
| Release support claim | Not approved | Not runtime-verified | Not runtime-verified |

**Power-loss testing:** not performed on any platform. K1–K5 kill processes; they do not simulate sudden machine power loss and must not be described as doing so.

## Product/package documentation reconciliation

1. **Lockfiles:** `SPEC.md`, README, and these notes record all three complete 26-pin lockfiles and their executed OSV audits. One Pillow finding is retained per target; macOS runtime checks remain outstanding.
2. **Demo:** the implementation and documentation now agree on seed `20170102`, four own accounts, 18 categories, 12 months, three recurring rules, all budget modes, two distinct identical purchases, and three reusable statements.
3. **Proof files:** `test_rows.py`, `test_feedback.py`, `test_lock_logging.py`, `test_timeouts.py`, and `test_accessibility.py` are cited where implemented; no nonexistent proof filename is substituted for evidence.
4. **Timeout evidence:** the file-I/O-hardening implementation and `test_timeouts.py` provide deterministic no-progress, recovery, cleanup, and pending-control evidence. Power loss remains untested.
5. **Source verification ZIP:** `scripts/package.py` now includes source, tests, documents, lockfiles/manifests, audits, notices, and licenses in deterministic `dist/personal-expense-manager.zip`, excluding runtime and personal data.
6. **Slices:** SPEC slice 7's implementation items are complete: populated benchmarks, both approved screenshots, copied-path evidence, and `FEATURE-COMPARISON.md` are present. Clean-release repetition and independent review remain separate pending gates.
7. **Startup currency:** the real new-ledger dialog offers all eight approved currencies with precision labels; cancellation creates no file, and existing ledgers retain their stored currency. `test_startup.py` and `test_currency.py` cover the behavior.
