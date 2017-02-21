"""Application use cases for accounts and general balanced entries."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from pem import repo
from pem.db import Database
from pem.domain import (
    CURRENCY_DECIMALS,
    MAX_MINOR_UNITS,
    display_name,
    format_amount,
    name_key,
    parse_amount,
    valid_date,
)
from pem.repo import AccountRow, RegisterRow, SplitRow

if TYPE_CHECKING:
    import sqlite3

ACCOUNT_KINDS = {"ASSET", "LIABILITY", "INCOME", "EXPENSE", "EQUITY"}


@dataclass(frozen=True)
class StatementCheck:
    currency: str
    balance: int
    difference: int
    entries: int
    candidates: tuple[tuple[int, str, int], ...]


@dataclass(frozen=True)
class EntrySplit:
    account_id: int
    amount: int
    memo: str = ""


@dataclass(frozen=True)
class EntryDetails:
    transaction_id: int
    on_date: str
    payee: str
    note: str
    source: str
    splits: tuple[EntrySplit, ...]


@dataclass(frozen=True)
class EntryReceipt:
    transaction_id: int
    message: str


@dataclass(frozen=True)
class RegisterPage:
    rows: list[RegisterRow]
    page: int
    page_count: int
    page_size: int
    total: int


class LedgerService:
    def __init__(self, database: Database) -> None:
        self.database = database

    def decimals(self) -> int:
        row = self.database.connection().execute("SELECT decimals FROM book WHERE id = 1").fetchone()
        if row is None:
            raise RuntimeError("Ledger has not been initialised")
        return int(row[0])

    def currency(self) -> str:
        row = self.database.connection().execute("SELECT currency FROM book WHERE id = 1").fetchone()
        if row is None:
            raise RuntimeError("Ledger has not been initialised")
        return str(row[0])

    def add_account(self, name: str, kind: str) -> AccountRow:
        cleaned = display_name(name)
        key = name_key(cleaned)
        if kind not in ACCOUNT_KINDS:
            raise ValueError("Choose an account type")
        with self.database.tx() as connection:
            if repo.find_account_by_key(connection, key) is not None:
                raise ValueError(f"Name in use: {cleaned}")
            account = repo.add_account(connection, kind, cleaned, key)
        return account

    def rename_account(self, account_id: int, new_name: str) -> str:
        cleaned = display_name(new_name)
        key = name_key(cleaned)
        with self.database.tx() as connection:
            account = self._account(connection, account_id)
            duplicate = repo.find_account_by_key(connection, key)
            if duplicate is not None and duplicate.id != account_id:
                raise ValueError(f"Name in use: {cleaned}")
            repo.rename_account(connection, account_id, cleaned, key)
        return f"Renamed account {account.name} to {cleaned}"

    def archive_account(self, account_id: int, archived: bool = True) -> str:
        with self.database.tx() as connection:
            account = self._account(connection, account_id)
            repo.set_account_archived(connection, account_id, archived)
        return f"{'Archived' if archived else 'Restored'} account {account.name}"

    def delete_account(self, account_id: int) -> str:
        with self.database.tx() as connection:
            account = self._account(connection, account_id)
            if account.system:
                raise ValueError(f"Cannot delete system account {account.name}")
            if repo.account_in_use(connection, account_id):
                raise ValueError(f"Cannot delete {account.name}: it is still in use; archive it instead")
            repo.delete_account(connection, account_id)
        return f"Deleted account {account.name}"

    def _account(self, connection: sqlite3.Connection, account_id: int) -> AccountRow:
        account = repo.find_account(connection, account_id)
        if account is None:
            raise ValueError("Account no longer exists")
        return account

    def list_accounts(self) -> list[AccountRow]:
        return repo.list_accounts(self.database.connection())

    def list_account_choices(self) -> list[AccountRow]:
        return repo.list_accounts(self.database.connection(), include_archived=False)

    def save_entry(
        self,
        on_date: str,
        payee: str,
        note: str,
        splits: list[EntrySplit],
        transaction_id: int | None = None,
    ) -> EntryReceipt:
        parsed_date = valid_date(on_date)
        cleaned_payee = display_name(payee)
        if not 2 <= len(splits) <= 100:
            raise ValueError("An entry needs between 2 and 100 splits")
        if any(split.amount == 0 or abs(split.amount) > MAX_MINOR_UNITS for split in splits):
            raise ValueError("Every split needs a non-zero amount within the allowed range")
        imbalance = sum(split.amount for split in splits)
        if imbalance != 0:
            difference = format_amount(abs(imbalance), self.decimals())
            direction = "missing" if imbalance > 0 else "extra"
            raise ValueError(f"Splits do not add up: {difference} {direction}")
        with self.database.tx() as connection:
            if transaction_id is not None and repo.entry_header(connection, transaction_id) is None:
                raise ValueError("Entry no longer exists")
            for split in splits:
                account = repo.find_account(connection, split.account_id)
                if account is None:
                    raise ValueError("Choose an existing account for every split")
                if account.archived and transaction_id is None:
                    raise ValueError(f"Archived account cannot receive new entries: {account.name}")
            txn_id = repo.add_entry(
                connection,
                on_date,
                cleaned_payee,
                note,
                [SplitRow(split.account_id, split.amount, split.memo) for split in splits],
                transaction_id,
            )
        month = parsed_date.strftime("%B")
        message = (
            f"Saved #{txn_id}: {cleaned_payee}, {format_amount(abs(splits[0].amount), self.decimals())} "
            f"on {parsed_date.day} {month} {parsed_date.year}"
        )
        return EntryReceipt(txn_id, message)

    def add_two_split_entry(
        self,
        on_date: str,
        payee: str,
        note: str,
        from_account_id: int,
        to_account_id: int,
        amount: int,
    ) -> EntryReceipt:
        if amount <= 0 or amount > MAX_MINOR_UNITS:
            raise ValueError("Enter an amount greater than zero")
        if from_account_id == to_account_id:
            raise ValueError("Choose two different accounts")
        return self.save_entry(
            on_date,
            payee,
            note,
            [EntrySplit(from_account_id, -amount), EntrySplit(to_account_id, amount)],
        )

    def get_entry(self, transaction_id: int) -> EntryDetails:
        connection = self.database.connection()
        header = repo.entry_header(connection, transaction_id)
        if header is None:
            raise ValueError("Entry no longer exists")
        splits = repo.entry_splits(connection, transaction_id)
        return EntryDetails(
            transaction_id,
            str(header[1]),
            str(header[2]),
            str(header[3]),
            str(header[4]),
            tuple(EntrySplit(split.account_id, split.amount, split.memo) for split in splits),
        )

    def delete_entry(self, transaction_id: int) -> EntryReceipt:
        details = self.get_entry(transaction_id)
        with self.database.tx() as connection:
            repo.delete_entry(connection, transaction_id)
        parsed_date = valid_date(details.on_date)
        message = (
            f"Deleted #{transaction_id}: {details.payee}, "
            f"{format_amount(abs(details.splits[0].amount), self.decimals())} "
            f"on {parsed_date.day} {parsed_date.strftime('%B')} {parsed_date.year}"
        )
        return EntryReceipt(transaction_id, message)

    def statement_check(self, account_id: int, through: str, closing: str) -> StatementCheck:
        try:
            cutoff = valid_date(through).isoformat()
        except ValueError as exc:
            raise ValueError("Enter a valid closing date in YYYY-MM-DD format") from exc
        if len(closing) > 32:
            raise ValueError("Enter a shorter balance")
        target = parse_amount(closing, self.decimals())
        connection = self.database.connection()
        account = self._account(connection, account_id)
        if account.archived or account.kind not in {"ASSET", "LIABILITY"}:
            raise ValueError("Choose an active asset or liability")
        rows = repo.statement_rows(connection, account_id, cutoff)
        balance = sum(row[2] for row in rows)
        difference = target - balance
        candidates = tuple(row for row in rows if row[2] == -difference)[:5] if difference else ()
        return StatementCheck(self.currency(), balance, difference, len(rows), candidates)

    def list_register(self, account_id: int) -> list[RegisterRow]:
        return repo.list_register(self.database.connection(), account_id)

    def register_page(self, account_id: int, page: int = 1, page_size: int = 200) -> RegisterPage:
        if page < 1 or not 1 <= page_size <= 200:
            raise ValueError("Invalid register page")
        connection = self.database.connection()
        total = repo.register_count(connection, account_id)
        page_count = max(1, (total + page_size - 1) // page_size)
        effective_page = min(page, page_count)
        rows = repo.register_page(connection, account_id, effective_page, page_size)
        return RegisterPage(rows, effective_page, page_count, page_size, total)

    def book_check(self) -> list[str]:
        return self.database.book_check()


__all__ = [
    "ACCOUNT_KINDS",
    "AccountRow",
    "CURRENCY_DECIMALS",
    "EntryDetails",
    "EntryReceipt",
    "EntrySplit",
    "LedgerService",
    "RegisterPage",
    "RegisterRow",
]
