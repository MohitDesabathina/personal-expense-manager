"""CSV parsing, durable bank-row identities, preview decisions, and transactional imports."""

from __future__ import annotations

import csv
import hashlib
import re
import sqlite3
import time
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path

from pem import repo
from pem.db import Database
from pem.domain import MAX_MINOR_UNITS, display_name, format_amount, parse_amount
from pem.file_io import read_file_bytes
from pem.repo import ImportCandidateRow, ImportObservedRow

MAX_CSV_BYTES = 5 * 1024 * 1024
MAX_CSV_ROWS = 20_000


@dataclass(frozen=True)
class CsvProfile:
    delimiter: str = ","
    encoding: str = "utf-8-sig"
    date_column: int = 0
    amount_column: int = 1
    text_column: int = 2
    reference_column: int | None = None
    date_format: str = "%Y-%m-%d"
    decimal_mark: str = "."
    sign_rule: str = "AS_SIGNED"
    has_header: bool = False


@dataclass(frozen=True)
class CsvIssue:
    line: int
    column: int
    reason: str


@dataclass(frozen=True)
class CsvRow:
    line: int
    on_date: str
    amount: int
    bank_text: str
    reference: str | None
    occurrence: int


@dataclass(frozen=True)
class CsvDocument:
    file_name: str
    sha256: str
    rows: tuple[CsvRow, ...]
    issues: tuple[CsvIssue, ...]


@dataclass(frozen=True)
class ImportCandidate:
    transaction_id: int
    on_date: str
    payee: str


@dataclass(frozen=True)
class ImportPreviewRow:
    line: int
    on_date: str
    display_date: str
    amount: int
    bank_text: str
    reference: str | None
    status: str
    key: str
    candidates: tuple[ImportCandidate, ...]


@dataclass(frozen=True)
class ImportPreview:
    rows: tuple[ImportPreviewRow, ...]
    issues: tuple[CsvIssue, ...]


@dataclass(frozen=True)
class ImportDecision:
    choice: str
    transaction_id: int | None = None


@dataclass(frozen=True)
class ImportRequest:
    decisions: dict[int, ImportDecision] = field(default_factory=dict)
    categories: dict[int, int] = field(default_factory=dict)
    force_lines: set[int] = field(default_factory=set)
    leave_unreadable: bool = False
    link_all: bool = False


@dataclass(frozen=True)
class ImportReceipt:
    message: str
    added: int
    linked: int
    already_there: int
    left_out: int
    transaction_ids: tuple[int, ...]


class ImportValidationError(ValueError):
    def __init__(self, issues: list[CsvIssue]) -> None:
        self.issues = tuple(issues)
        summary = "; ".join(f"line {issue.line}, column {issue.column}: {issue.reason}" for issue in issues)
        super().__init__(summary or "The import needs a decision")


@dataclass(frozen=True)
class _Fingerprint:
    key: str
    identity_key: str
    payload_sha256: str
    base_fingerprint: str


@dataclass
class _Plan:
    row: CsvRow
    fingerprint: _Fingerprint
    status: str
    existing: ImportObservedRow | None
    candidates: list[ImportCandidateRow]
    choice: str = ""
    link_transaction_id: int | None = None


def hash_fields(domain: str, *fields: str) -> str:
    digest = hashlib.sha256()
    for value in (domain, *fields):
        encoded = value.encode("utf-8")
        digest.update(len(encoded).to_bytes(4, "big"))
        digest.update(encoded)
    return digest.hexdigest()


def normalised_bank_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split()).casefold()


def base_fingerprint(on_date: str, amount: int, bank_text: str) -> str:
    return hash_fields("row-base", on_date, str(amount), normalised_bank_text(bank_text))


def unreferenced_identity(base: str, occurrence: int) -> str:
    return hash_fields("row", base, str(occurrence))


def fingerprint(row: CsvRow) -> _Fingerprint:
    base = base_fingerprint(row.on_date, row.amount, row.bank_text)
    payload = hash_fields("payload", row.on_date, str(row.amount), normalised_bank_text(row.bank_text))
    if row.reference is not None:
        reference = row.reference.strip()
        identity = hash_fields("ref", reference)
        key = hash_fields("ref-revision", reference, row.on_date, str(row.amount), normalised_bank_text(row.bank_text))
        payload = hash_fields("payload", reference, row.on_date, str(row.amount), normalised_bank_text(row.bank_text))
    else:
        identity = unreferenced_identity(base, row.occurrence)
        key = identity
    return _Fingerprint(key, identity, payload, base)


def _validate_profile(profile: CsvProfile) -> None:
    if len(profile.delimiter) != 1 or profile.delimiter in ('"', "\r", "\n"):
        raise ValueError("Choose a one-character CSV delimiter")
    if profile.encoding not in ("utf-8-sig", "utf-8", "cp1252"):
        raise ValueError("Choose UTF-8 or Windows-1252 encoding")
    columns = [profile.date_column, profile.amount_column, profile.text_column]
    if profile.reference_column is not None:
        columns.append(profile.reference_column)
    if any(column < 0 for column in columns) or len(set(columns)) != len(columns):
        raise ValueError("Choose distinct, non-negative CSV columns")
    if profile.decimal_mark not in (".", ",") or profile.sign_rule not in ("AS_SIGNED", "REVERSED"):
        raise ValueError("Choose a valid amount format")
    if not profile.date_format:
        raise ValueError("Choose a date format")


def _parse_bank_amount(raw: str, profile: CsvProfile, decimals: int) -> int:
    text = raw.strip()
    if profile.decimal_mark == ".":
        amount = parse_amount(text, decimals)
    else:
        if not re.fullmatch(r"-?[0-9]+(?:,[0-9]+)?", text):
            raise ValueError("Enter a valid bank amount")
        amount = parse_amount(text.replace(",", "."), decimals)
    if amount == 0:
        raise ValueError("Amount is zero")
    if profile.sign_rule == "REVERSED":
        amount = -amount
    if abs(amount) > MAX_MINOR_UNITS:
        raise ValueError("Amount is too large")
    return amount


def read_csv(path: Path, profile: CsvProfile, decimals: int) -> CsvDocument:
    _validate_profile(profile)
    data = read_file_bytes(path)
    if len(data) > MAX_CSV_BYTES:
        raise ValueError("CSV files must be at most 5 MB")
    digest = hashlib.sha256(data).hexdigest()
    decoded_lines: list[str] = []
    for line_number, raw_line in enumerate(data.splitlines(keepends=True), start=1):
        try:
            decoded_lines.append(raw_line.decode(profile.encoding, errors="strict"))
        except UnicodeDecodeError as error:
            raise UnicodeError(
                f"Cannot decode line {line_number} as {profile.encoding}; try the other encoding"
            ) from error
    required_column = max(profile.date_column, profile.amount_column, profile.text_column)
    if profile.reference_column is not None:
        required_column = max(required_column, profile.reference_column)
    rows: list[CsvRow] = []
    issues: list[CsvIssue] = []
    occurrences: dict[str, int] = {}
    reader = csv.reader(decoded_lines, delimiter=profile.delimiter, strict=True)
    previous_end = 0
    try:
        for record_number, record in enumerate(reader, start=1):
            start_line = previous_end + 1
            previous_end = reader.line_num
            if record_number > MAX_CSV_ROWS:
                raise ValueError("CSV files must contain at most 20,000 rows")
            if profile.has_header and record_number == 1:
                continue
            if not record or all(not cell.strip() for cell in record):
                continue
            if len(record) <= required_column:
                issues.append(CsvIssue(start_line, 0, f"Expected at least {required_column + 1} columns"))
                continue
            try:
                parsed_date = datetime.strptime(record[profile.date_column].strip(), profile.date_format).date()
            except ValueError:
                issues.append(CsvIssue(start_line, profile.date_column + 1, "Invalid date"))
                continue
            on_date = parsed_date.isoformat()
            try:
                amount = _parse_bank_amount(record[profile.amount_column], profile, decimals)
            except ValueError as error:
                issues.append(CsvIssue(start_line, profile.amount_column + 1, str(error)))
                continue
            try:
                bank_text = display_name(record[profile.text_column])
            except ValueError:
                issues.append(CsvIssue(start_line, profile.text_column + 1, "Bank text is empty"))
                continue
            reference = None
            if profile.reference_column is not None:
                reference = record[profile.reference_column].strip() or None
            occurrence = 0
            if reference is None:
                base = base_fingerprint(on_date, amount, bank_text)
                occurrence = occurrences.get(base, 0) + 1
                occurrences[base] = occurrence
            rows.append(CsvRow(start_line, on_date, amount, bank_text, reference, occurrence))
    except csv.Error:
        issues.append(CsvIssue(max(1, reader.line_num), 0, "Malformed CSV quoting"))
    return CsvDocument(path.name, digest, tuple(rows), tuple(issues))


def _candidate_models(rows: list[ImportCandidateRow]) -> tuple[ImportCandidate, ...]:
    return tuple(ImportCandidate(row.transaction_id, row.on_date, row.payee) for row in rows)


# Dates were validated and normalized by the CSV parser. Avoid thousands
# of locale lookups and strptime calls while building a large preview.
_MONTHS = tuple(date(2000, month, 1).strftime("%B") for month in range(1, 13))


def _display_date(on_date: str) -> str:
    parsed = date.fromisoformat(on_date)
    return f"{parsed.day} {_MONTHS[parsed.month - 1]} {parsed.year}"


class ImportService:
    def __init__(self, database: Database, row_delay: float = 0) -> None:
        self.database = database
        self.row_delay = row_delay

    def decimals(self) -> int:
        row = self.database.connection().execute("SELECT decimals FROM book WHERE id = 1").fetchone()
        if row is None:
            raise RuntimeError("Ledger has not been initialised")
        return int(row[0])

    def get_import_profile(self, account_id: int) -> CsvProfile | None:
        stored = repo.get_import_profile(self.database.connection(), account_id)
        if stored is None:
            return None
        return CsvProfile(
            stored.delimiter,
            stored.encoding,
            stored.date_column,
            stored.amount_column,
            stored.text_column,
            stored.reference_column,
            stored.date_format,
            stored.decimal_mark,
            stored.sign_rule,
            stored.has_header,
        )

    def preview_file(self, path: Path, account_id: int, profile: CsvProfile) -> ImportPreview:
        return self.preview_import(read_csv(path, profile, self.decimals()), account_id, profile)

    def import_file(
        self, path: Path, account_id: int, profile: CsvProfile, request: ImportRequest | None = None
    ) -> ImportReceipt:
        document = read_csv(path, profile, self.decimals())
        return self.commit_import(document, account_id, profile, request)

    def preview_import(self, document: CsvDocument, account_id: int, profile: CsvProfile) -> ImportPreview:
        _validate_profile(profile)
        connection = self.database.connection()
        self._check_import_account(connection, account_id)
        plans = self._plans(connection, document, account_id)
        return ImportPreview(
            tuple(
                ImportPreviewRow(
                    plan.row.line,
                    plan.row.on_date,
                    _display_date(plan.row.on_date),
                    plan.row.amount,
                    plan.row.bank_text,
                    plan.row.reference,
                    plan.status,
                    plan.fingerprint.key,
                    _candidate_models(plan.candidates),
                )
                for plan in plans
            ),
            document.issues,
        )

    def commit_import(
        self,
        document: CsvDocument,
        account_id: int,
        profile: CsvProfile,
        request: ImportRequest | None = None,
    ) -> ImportReceipt:
        _validate_profile(profile)
        request = request or ImportRequest()
        with self.database.tx() as connection:
            self._check_import_account(connection, account_id)
            issues = list(document.issues) if not request.leave_unreadable else []
            plans = self._plans(connection, document, account_id)
            self._apply_choices(connection, account_id, plans, request)
            for plan in plans:
                if plan.status in ("REFERENCE_CHANGED", "POSSIBLE_MATCH") and not plan.choice:
                    issues.append(CsvIssue(plan.row.line, 0, "Choose Add, Link or Leave out"))
                if plan.choice == "LINK" and plan.link_transaction_id not in {
                    candidate.transaction_id for candidate in plan.candidates
                }:
                    issues.append(CsvIssue(plan.row.line, 0, "Choose one of the offered entries to link"))
            if issues:
                raise ImportValidationError(issues)
            categories = self._categories(connection, plans, request.categories)
            profile_row = repo.ImportProfileRow(
                account_id,
                profile.delimiter,
                profile.encoding,
                profile.date_column,
                profile.amount_column,
                profile.text_column,
                profile.reference_column,
                profile.date_format,
                profile.decimal_mark,
                profile.sign_rule,
                profile.has_header,
            )
            repo.upsert_import_profile(connection, profile_row)
            added = sum(plan.choice == "ADD" for plan in plans)
            linked = sum(plan.choice == "LINK" for plan in plans)
            already_there = sum(
                plan.status == "ALREADY_IMPORTED"
                and plan.existing is not None
                and plan.existing.disposition != "LEFT_OUT"
                for plan in plans
            )
            already_there += sum(plan.status == "ALREADY_IMPORTED" and plan.existing is None for plan in plans)
            left_out = len(document.issues) if request.leave_unreadable else 0
            left_out += sum(plan.choice == "LEFT_OUT" for plan in plans)
            left_out += sum(
                plan.status == "ALREADY_IMPORTED"
                and plan.existing is not None
                and plan.existing.disposition == "LEFT_OUT"
                for plan in plans
            )
            file_id = repo.add_import_file(
                connection,
                account_id,
                document.file_name,
                document.sha256,
                datetime.now(UTC).isoformat(),
                added,
            )
            transaction_ids: list[int] = []
            for plan in plans:
                if plan.status == "ALREADY_IMPORTED":
                    continue
                observed = self._observed_for_write(connection, account_id, plan, file_id)
                if plan.choice == "LEFT_OUT":
                    repo.set_import_disposition(connection, observed.id, "LEFT_OUT")
                    continue
                repo.set_import_disposition(connection, observed.id, "LINKED")
                if plan.choice == "LINK":
                    if plan.link_transaction_id is None:
                        raise RuntimeError("Validated link lost its transaction")
                    repo.add_import_link(connection, observed.id, plan.link_transaction_id)
                    continue
                if plan.choice != "ADD":
                    raise RuntimeError("Import planner left a row undecided")
                category_id = categories[plan.row.line]
                transaction_id = repo.add_entry(
                    connection,
                    plan.row.on_date,
                    plan.row.bank_text,
                    "",
                    [
                        repo.SplitRow(account_id, plan.row.amount, ""),
                        repo.SplitRow(category_id, -plan.row.amount, ""),
                    ],
                    source="IMPORT",
                )
                repo.add_import_link(connection, observed.id, transaction_id)
                transaction_ids.append(transaction_id)
                if self.row_delay:
                    time.sleep(self.row_delay)
        message = (
            f"Added {added}, linked {linked}, already there {already_there}, left out {left_out}, "
            f"from {document.file_name}"
        )
        return ImportReceipt(message, added, linked, already_there, left_out, tuple(transaction_ids))

    @staticmethod
    def _check_import_account(connection: sqlite3.Connection, account_id: int) -> None:
        account = repo.find_account(connection, account_id)
        if account is None or account.kind not in ("ASSET", "LIABILITY"):
            raise ValueError("Choose an asset or liability account for import")
        if account.archived:
            raise ValueError("Restore the account before importing")

    def _possible_candidates(
        self, connection: sqlite3.Connection, account_id: int, row: CsvRow,
        document_keys: set[str], first: str, last: str,
    ) -> list[ImportCandidateRow]:
        candidates = repo.import_candidate_rows(connection, account_id, row.amount, row.on_date)
        if not candidates:
            return []
        result = []
        for candidate in candidates:
            if candidate.source == "IMPORT":
                if not first <= candidate.on_date <= last:
                    continue
                if repo.transaction_import_keys(connection, candidate.transaction_id) & document_keys:
                    continue
            result.append(candidate)
        return result

    def _plans(self, connection: sqlite3.Connection, document: CsvDocument, account_id: int) -> list[_Plan]:
        plans: list[_Plan] = []
        seen_keys: set[str] = set()
        seen_identities: set[str] = set()
        if not document.rows:
            return plans
        # Build the statement index once per preview or commit. It must
        # include later rows as well as the prefix already seen.
        fingerprints = [fingerprint(row) for row in document.rows]
        document_keys = {item.key for item in fingerprints}
        first = min(row.on_date for row in document.rows)
        last = max(row.on_date for row in document.rows)
        for row, current in zip(document.rows, fingerprints, strict=True):
            existing = repo.find_import_row(connection, account_id, current.key)
            if existing is None and current.key in seen_keys:
                plans.append(_Plan(row, current, "ALREADY_IMPORTED", None, []))
                continue
            if existing is not None:
                plans.append(_Plan(row, current, "ALREADY_IMPORTED", existing, []))
                seen_keys.add(current.key)
                seen_identities.add(current.identity_key)
                continue
            identity_rows = repo.import_identity_rows(connection, account_id, current.identity_key)
            if row.reference is not None and (identity_rows or current.identity_key in seen_identities):
                candidates = repo.identity_link_candidates(connection, account_id, current.identity_key, row.on_date)
                plans.append(_Plan(row, current, "REFERENCE_CHANGED", None, candidates))
            else:
                candidates = []
                if row.reference is None:
                    candidates = self._possible_candidates(connection, account_id, row, document_keys, first, last)
                status = "POSSIBLE_MATCH" if candidates else "NEW"
                plans.append(_Plan(row, current, status, None, candidates))
            seen_keys.add(current.key)
            seen_identities.add(current.identity_key)
        return plans

    def _apply_choices(
        self, connection: sqlite3.Connection, account_id: int, plans: list[_Plan], request: ImportRequest
    ) -> None:
        used_for_link_all: set[int] = set()
        reserved_keys = {plan.fingerprint.key for plan in plans}
        for plan in plans:
            if plan.status == "ALREADY_IMPORTED":
                plan.choice = "ALREADY_IMPORTED"
                if plan.row.line in request.force_lines:
                    plan.status = "NEW"
                    plan.choice = "ADD"
                    if plan.row.reference is None:
                        occurrence = 1
                        while True:
                            forced_candidate = fingerprint(replace(plan.row, occurrence=occurrence))
                            persisted = repo.find_import_row(connection, account_id, forced_candidate.key)
                            if persisted is None and forced_candidate.key not in reserved_keys:
                                plan.fingerprint = forced_candidate
                                reserved_keys.add(forced_candidate.key)
                                break
                            occurrence += 1
                continue
            if plan.status == "NEW":
                plan.choice = "ADD"
                continue
            decision = request.decisions.get(plan.row.line)
            if decision is not None:
                if decision.choice not in ("ADD", "LINK", "LEFT_OUT"):
                    raise ValueError("Unknown import decision")
                plan.choice = decision.choice
                plan.link_transaction_id = decision.transaction_id
            elif request.link_all:
                link_candidate = next(
                    (item for item in plan.candidates if item.transaction_id not in used_for_link_all), None
                )
                if link_candidate is not None:
                    plan.choice = "LINK"
                    plan.link_transaction_id = link_candidate.transaction_id
                    used_for_link_all.add(link_candidate.transaction_id)

    def _categories(
        self, connection: sqlite3.Connection, plans: list[_Plan], selected: dict[int, int]
    ) -> dict[int, int]:
        result: dict[int, int] = {}
        for plan in plans:
            if plan.choice != "ADD":
                continue
            if plan.row.line in selected:
                category = repo.find_account(connection, selected[plan.row.line])
                if category is None or category.archived or category.kind not in ("EXPENSE", "INCOME"):
                    raise ValueError("Choose an active income or expense category")
            else:
                name = "uncategorised income" if plan.row.amount > 0 else "uncategorised spending"
                category = repo.find_account_by_key(connection, name)
                if category is None:
                    raise RuntimeError("Default import category is missing")
            result[plan.row.line] = category.id
        return result

    def _observed_for_write(
        self, connection: sqlite3.Connection, account_id: int, plan: _Plan, file_id: int
    ) -> ImportObservedRow:
        if plan.existing is not None and plan.fingerprint.key == plan.existing.key:
            return plan.existing
        current = repo.find_import_row(connection, account_id, plan.fingerprint.key)
        if current is not None:
            return current
        row_id = repo.add_import_row(
            connection,
            account_id,
            plan.fingerprint.key,
            plan.fingerprint.identity_key,
            plan.fingerprint.payload_sha256,
            file_id,
            plan.row.line,
            plan.row.on_date,
            plan.row.amount,
            plan.row.bank_text,
            "UNDECIDED",
        )
        created = repo.find_import_row(connection, account_id, plan.fingerprint.key)
        if created is None or created.id != row_id:
            raise RuntimeError("Import observation was not persisted")
        return created


__all__ = [
    "CsvDocument",
    "CsvIssue",
    "CsvProfile",
    "CsvRow",
    "ImportCandidate",
    "ImportDecision",
    "ImportPreview",
    "ImportPreviewRow",
    "ImportReceipt",
    "ImportRequest",
    "ImportService",
    "ImportValidationError",
    "base_fingerprint",
    "fingerprint",
    "format_amount",
    "hash_fields",
    "read_csv",
    "unreferenced_identity",
]
