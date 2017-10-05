# Personal Expense Manager — feature comparison

**Research date:** 28 December 2026  
**Implementation evidence:** Windows working tree described by `STATUS.md` and `BENCHMARK.md`  
**Alternatives:** GnuCash and Actual Budget  
**Method:** Documentation-based feature and workflow comparison

This document compares approved and implemented behavior. It does not claim feature parity, comparative performance, interoperability, security superiority, or release approval. GnuCash and Actual Budget were not installed or run for this comparison. “Not established” means that the cited official material did not establish the specific behavior; it does not mean the product lacks the feature.

## Summary

Personal Expense Manager is deliberately narrower than either alternative. It now has working-tree evidence for its complete core workflow: exact double-entry accounting, general splits, CSV imports with durable duplicate decisions, anchored recurring entries, three budget rollover modes, monthly reports, and authenticated encrypted backups. GnuCash and Actual Budget remain mature feature supersets in areas such as search, reconciliation, additional import formats, reporting options, and multi-device or investment workflows.

The application's clearest design distinctions are its explicit duplicate-decision history, exact three-mode rollover rules, exact monthly accounting identity, and password-based authenticated `.pemb` backup format. These are implementation properties supported by its own tests, not claims that it is universally safer or better than the alternatives.

Windows evidence does not establish macOS readiness. Process-kill tests do not establish power-loss durability. Final timeout, keyboard/layout, privacy-matrix, dependency-audit, and independent-release evidence must be read from `STATUS.md` and the release evidence matrix rather than inferred from this comparison.

## Approved capability comparison

| Capability | Personal Expense Manager: implemented working-tree behavior | GnuCash: documented behavior | Actual Budget: documented behavior | Comparison |
|---|---|---|---|---|
| Exact money and arithmetic | Signed integer minor units; 0/2/3-decimal currencies; 10,000 seeded parser round trips; source scan rejects floating-point amounts and rounding outside charts. | Stores amounts and values as rational numbers rather than floating-point approximations. [G10] | The reviewed pages did not establish the internal numeric representation or equivalent parser coverage. | App 02 has explicit parser and accounting-path evidence; this is not a claim that every calculation in either alternative was audited. |
| Double-entry splits | STRICT SQLite schema; 2–100 splits; transfers; commit-time enforcement of balance and split count. | Double entry and arbitrary split transactions are foundational. [G1] | Split children sum to the parent; linked two-sided transfers are documented. [A4] [A5] | All three support split workflows. GnuCash additionally documents hierarchical accounts; Actual documents linked transfer behavior. |
| Register and entry workflow | Add, edit, delete, stable numbers, 200-row pages, running balances, and typed/import/recurring origins. | Mature registers and transaction/split views. [G1] | Register with running balance, search, filters, splits, and reconciliation. [A13] | Actual and GnuCash expose broader register workflows. App 02 deliberately omits search and reconciliation. |
| Write feedback | Named post-commit feedback across core, import, planning, report, and backup workflows; pending-write guards. | SQL storage saves on commit; XML storage saves on command. [G2] | No equivalent universal named-notification contract was established in the reviewed documentation. | App 02's contract is explicit; no comparative usability conclusion is drawn. |
| CSV import | Per-account saved profiles, strict decoding, preview, explicit unreadable-row decisions, and all-or-nothing commit. | CSV/OFX import, field mapping, saved settings, optional error skipping, and matcher-assisted review. [G9] | CSV, QIF, OFX, QFX, and CAMT import with mappings and automatic duplicate avoidance. [A1] | Both alternatives support more formats and mature import facilities. App 02 is intentionally CSV-only and conservative. |
| Duplicate and revision handling | D1–D14 evidence for idempotent reimport, overlapping statements, genuine identical purchases, referenced revisions, Add/Link/Leave out, forced re-add, and deleted-link history. | Matcher review and learned destination-account behavior are documented; equivalence to App 02's decision model was not established. [G9] | Bank ID first, then nearby date/equal amount/similar payee; imported data can update a matched manual entry; reimporting deleted transactions is configurable. [A1] | App 02 never silently fuzzy-merges. Its narrow semantics are tested, but no general safety ranking is claimed. |
| Recurring entries | Anchored daily/weekly/monthly/yearly schedules; month-end and leap handling; manual post/skip; durable occurrence history across restart and clock reversal. | Scheduled transactions can run automatically or be reviewed through “Since Last Run,” with advance creation and reminders. [G5] | Recurring schedules support automatic posting or manual approval, approximate amounts, rules, and upcoming windows. [A3] | Both alternatives document broader automation. App 02 deliberately requires a click before posting. |
| Budget rollover | Explicit NONE, SURPLUS, and ALL modes; temporary overrides; zero-versus-tombstone behavior; carry recomputed from entries. | Budget periods, account selection, values, and reports are documented; equivalent three-mode and tombstone semantics were not established. [G8] | Envelope balances roll over leftover funds. Ordinary overspending affects the next month's “To budget”; optional overspending rollover preserves negative category balances. [A2] | Actual's default overspending behavior is materially different. No exact parity is claimed. |
| Monthly report | Exact `Own(end) - Own(start) = income - spending + equity_flow`; account/category/budget figures; two charts; escaped self-contained HTML. | Many customizable reports and charts, including HTML export. [G1] | Custom table, bar, line, area, and donut reports; built-in net-worth and cash-flow reports. [A6] [A14] | Alternatives offer substantially broader reporting. App 02 proves one precise monthly identity and export contract. |
| Backup and restore | Argon2id/XChaCha20-Poly1305 `.pemb`; checked replacement; corruption rejection; in-memory validation; pre-restore safety copy. | XML timestamped backups and log replay are documented. SQL users need backend-appropriate copies; SQL log replay is not supported. [G3] [G4] | Desktop automatic/manual backups and ZIP export/reimport are documented. Password encryption of exported ZIPs was not established by the reviewed pages. [A7] [A8] [A9] | App 02's authenticated portable backup is a real implemented distinction within its narrow scope, not a universal security ranking. |
| Crash consistency | K1–K5 cover confirmed writes, hot-journal rollback, post-commit import recovery, restore interruption, and a journal-off control. | XML and SQL backends have different save and recovery behavior. [G2] [G3] [G4] | Local-first storage and backup/export workflows are documented; the exact App 02 crash contract was not established. [A8] [A9] [A10] | App 02's evidence concerns its own process-kill scenarios only. Power loss is not tested. |
| Privacy and networking | No application network code, accounts, telemetry, or bank feed; metadata-only logs; packaged socket-blocked smoke. | Local XML/SQLite storage is documented; optional online functionality is outside this comparison. [G2] | Local-first offline use with optional server synchronization and linked bank sync. [A1] [A10] | Actual's optional sync is a broader feature, not a defect. App 02 deliberately excludes it. |
| Local-file encryption | Live SQLite ledger, restore safety copy, and exported HTML are not application-encrypted; backups are encrypted. | No built-in file password; encrypted filesystem recommended. [G10] | Local device data remains unencrypted; E2EE protects server-held budget data rather than local files or bank-sync tokens. [A10] | Backup encryption must not be confused with live-ledger encryption for any of these products. |
| Responsiveness and scale | Measured on 100,000 entries/248,750 splits; final recorded register, budget, report, import, backup, restore, startup, and heartbeat targets passed. | No equivalent quantitative target was assessed. | No equivalent quantitative target was assessed. | These are App 02 measurements only, not comparative speed results. Final release evidence and remaining timeout coverage stay in `STATUS.md`. |
| Keyboard, themes, and accessibility | Light/dark palettes, keyboard bindings, contrast and scaling checks; complete release coverage remains an explicit status item. | A directly equivalent accessibility contract was not established in the cited sections. | Themes are documented; a directly equivalent complete accessibility contract was not established. [A7] | App 02's pinned Tk 9.0 runtime does not provide the screen-reader support described for Tk 9.1. No screen-reader certification is claimed. |
| Offline installation and platforms | Pinned Windows runtime, hash-locked wheels, online/offline setup, copied-path packaged smoke. macOS scripts/manifests exist but are not runtime-verified. | Not assessed as an installation benchmark. | Not assessed as an installation benchmark. | No Mac support or comparative installation claim is made. |

## Deliberately excluded workflows

| Workflow | App 02 scope | Alternative documentation | Boundary |
|---|---|---|---|
| Statement reconciliation | Out of scope | GnuCash documents cleared/reconciled states. [G6] Actual documents statement-balance reconciliation and transaction locking. [A11] | Strong future candidate, but it needs separate data-model and acceptance approval. |
| Text search and filtering | Out of scope | Actual documents register search and filters. [A13] | Paging remains the approved large-register mechanism; search would be a separate feature. |
| Automatic categorisation and rules | Out of scope | GnuCash documents matcher-assisted review and learned accounts. [G9] Actual documents payee rules and optional category learning. [A12] | Adding this would change review, predictability, and test obligations. |
| OFX/QIF and other formats | Out of scope | GnuCash and Actual document additional import workflows. [G1] [G9] [A1] | CSV remains the approved boundary. |
| Bank connections and synchronization | Out of scope | Actual documents bank sync and optional multi-device synchronization. [A1] [A10] | Network, credential, conflict, and privacy semantics require separate approval. |
| Multiple currencies in one ledger | Out of scope | GnuCash documents currencies, exchange rates, and trading accounts. [G7] | App 02 supports one selected currency per ledger, not exchange-rate accounting. |
| Nested categories/accounts | Out of scope | GnuCash documents hierarchical accounts. [G1] | App 02 remains flat. |
| Tags and undo/redo | Out of scope | Actual includes undo/redo in its official overview. [A14] | Undo would interact with every write, import, and restore transaction. |
| Investments and tax workflows | Out of scope | GnuCash's broader guide covers substantially more accounting workflows. [G1] | No scope change is implied. |
| Live-ledger password/encryption | Out of scope | GnuCash and Actual recommend appropriate device/filesystem protection. [G10] [A10] | App 02 encrypts backups, not the live database. |
| Forgotten-backup-password recovery | Out of scope | Actual documents serious lost-password consequences for E2EE; this is not the same format. [A10] | App 02 explicitly warns that its `.pemb` password cannot be recovered. |
| Screen-reader support | Out of scope for the pinned runtime | No equivalent claim is made for the alternatives in this review. | Keyboard, contrast, and scaling obligations remain separate and are not waived. |

## Findings and decision boundaries

1. **Preserve the duplicate-decision model during future work.** Repeated files, identical purchases, revised references, deleted links, forced re-adds, and explicit unreadable-row decisions are acceptance contracts, not optional polish. [G9] [A1]
2. **Do not collapse the three rollover modes into a generic rollover checkbox.** Actual's overspending behavior is different, and the reviewed GnuCash material does not establish App 02's formulas. [A2] [G8]
3. **Keep backup claims precise.** Authenticated backup/restore is implemented, but live data and safety copies remain readable, forgotten passwords are unrecoverable, and power-loss durability is untested. [G10] [A10]
4. **Evaluate reconciliation and search separately.** Both complement monthly statements and large ledgers, but neither is silently added to R5/R6 or the register requirement. [G6] [A11] [A13]
5. **Do not turn this comparison into a parity or performance claim.** The alternatives were not run, and App 02's benchmarks measure only its own approved workloads.
6. **Keep platform and release claims evidence-gated.** Consult `STATUS.md`, `BENCHMARK.md`, the release evidence matrix, and the independent review for final acceptance.

## Official source register

All sources below were reviewed on 28 December 2026. GnuCash wiki pages are identified separately from its guide and manual.

| Key | Official source | URL |
|---|---|---|
| G1 | GnuCash Tutorial and Guide — double entry, splits, hierarchy, reports, imports, storage, schedules, and budgets | https://code.gnucash.org/docs/C/gnucash-guide.pdf |
| G2 | GnuCash Guide — data files and storage backends | https://code.gnucash.org/docs/C/gnucash-guide/basics-files1.html |
| G3 | GnuCash Guide — backing up and recovering data | https://code.gnucash.org/docs/C/gnucash-guide/basics-backup1.html |
| G4 | GnuCash Wiki — backup | https://wiki.gnucash.org/wiki/Backup |
| G5 | GnuCash Guide — scheduled transactions | https://code.gnucash.org/docs/C/gnucash-guide/txns-sxn1.html |
| G6 | GnuCash Guide — reconciliation | https://code.gnucash.org/docs/C/gnucash-guide/txns-reconcile1.html |
| G7 | GnuCash Guide — multiple currencies | https://code.gnucash.org/docs/C/gnucash-guide/chapter_currency.html |
| G8 | GnuCash Guide — budgets | https://code.gnucash.org/docs/C/gnucash-guide/chapter_budgets.html |
| G9 | GnuCash Manual — importing transactions | https://www.gnucash.org/docs/v5/C/gnucash-manual/trans-import.html |
| G10 | GnuCash Wiki — FAQ | https://wiki.gnucash.org/wiki/FAQ |
| A1 | Actual Budget — importing transactions | https://actualbudget.org/docs/transactions/importing/ |
| A2 | Actual Budget — budgeting | https://actualbudget.org/docs/budgeting/ |
| A3 | Actual Budget — schedules | https://actualbudget.org/docs/schedules/ |
| A4 | Actual Budget — split transactions | https://actualbudget.org/docs/transactions/split-transactions/ |
| A5 | Actual Budget — transfers | https://actualbudget.org/docs/transactions/transfers/ |
| A6 | Actual Budget — custom reports | https://actualbudget.org/docs/reports/custom-reports/ |
| A7 | Actual Budget — settings | https://actualbudget.org/docs/settings/ |
| A8 | Actual Budget — backups | https://actualbudget.org/docs/backup-restore/backup/ |
| A9 | Actual Budget — restore | https://actualbudget.org/docs/backup-restore/restore/ |
| A10 | Actual Budget — syncing across devices | https://actualbudget.org/docs/getting-started/sync/ |
| A11 | Actual Budget — reconciliation | https://actualbudget.org/docs/accounts/reconciliation/ |
| A12 | Actual Budget — payees | https://actualbudget.org/docs/transactions/payees/ |
| A13 | Actual Budget — accounts tour | https://actualbudget.org/docs/tour/accounts/ |
| A14 | Actual Budget — official overview | https://actualbudget.org/ |

[G1]: https://code.gnucash.org/docs/C/gnucash-guide.pdf
[G2]: https://code.gnucash.org/docs/C/gnucash-guide/basics-files1.html
[G3]: https://code.gnucash.org/docs/C/gnucash-guide/basics-backup1.html
[G4]: https://wiki.gnucash.org/wiki/Backup
[G5]: https://code.gnucash.org/docs/C/gnucash-guide/txns-sxn1.html
[G6]: https://code.gnucash.org/docs/C/gnucash-guide/txns-reconcile1.html
[G7]: https://code.gnucash.org/docs/C/gnucash-guide/chapter_currency.html
[G8]: https://code.gnucash.org/docs/C/gnucash-guide/chapter_budgets.html
[G9]: https://www.gnucash.org/docs/v5/C/gnucash-manual/trans-import.html
[G10]: https://wiki.gnucash.org/wiki/FAQ
[A1]: https://actualbudget.org/docs/transactions/importing/
[A2]: https://actualbudget.org/docs/budgeting/
[A3]: https://actualbudget.org/docs/schedules/
[A4]: https://actualbudget.org/docs/transactions/split-transactions/
[A5]: https://actualbudget.org/docs/transactions/transfers/
[A6]: https://actualbudget.org/docs/reports/custom-reports/
[A7]: https://actualbudget.org/docs/settings/
[A8]: https://actualbudget.org/docs/backup-restore/backup/
[A9]: https://actualbudget.org/docs/backup-restore/restore/
[A10]: https://actualbudget.org/docs/getting-started/sync/
[A11]: https://actualbudget.org/docs/accounts/reconciliation/
[A12]: https://actualbudget.org/docs/transactions/payees/
[A13]: https://actualbudget.org/docs/tour/accounts/
[A14]: https://actualbudget.org/
