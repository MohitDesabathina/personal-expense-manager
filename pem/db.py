"""SQLite connection, transaction, locking, and integrity boundaries."""

from __future__ import annotations

import sqlite3
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path

from pem.domain import CURRENCY_DECIMALS
from pem.lock import InstanceLock

APPLICATION_ID = 0x50454D31
SCHEMA_VERSION = 1


class DamagedLedgerError(sqlite3.DatabaseError):
    def __init__(self) -> None:
        super().__init__("The ledger is damaged. Restore an encrypted backup into a new file.")


class LedgerWriteError(sqlite3.OperationalError):
    pass


def _write_error(error: sqlite3.OperationalError) -> LedgerWriteError:
    detail = str(error).lower()
    if "busy" in detail or "locked" in detail:
        return LedgerWriteError("The ledger is locked by another program. Try again after it finishes.")
    return LedgerWriteError(
        "The ledger could not be changed. Check available disk space and folder write permission, then try again."
    )


def book_check(connection: sqlite3.Connection) -> list[str]:
    problems: list[str] = []
    rows = connection.execute(
        "SELECT txn.id, txn.imbalance, txn.split_count, "
        "COALESCE(SUM(split.amount), 0), COUNT(split.id) "
        "FROM txn LEFT JOIN split ON split.txn_id = txn.id "
        "GROUP BY txn.id, txn.imbalance, txn.split_count ORDER BY txn.id"
    ).fetchall()
    for txn_id, imbalance, split_count, actual_sum, actual_count in rows:
        if (imbalance, split_count) != (actual_sum, actual_count):
            problems.append(f"transaction {txn_id} summary mismatch")
        if actual_sum != 0 or actual_count < 2:
            problems.append(f"transaction {txn_id} is not balanced")
    integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
    if integrity != "ok":
        problems.append("SQLite integrity_check failed")
    foreign_keys = connection.execute("PRAGMA foreign_key_check").fetchall()
    if foreign_keys:
        problems.append("SQLite foreign_key_check failed")
    return problems


class Database:
    def __init__(self, path: Path, before_commit_delay: float = 0, after_commit_delay: float = 0) -> None:
        self.path = path
        self.before_commit_delay = before_commit_delay
        self.after_commit_delay = after_commit_delay
        self._connection: sqlite3.Connection | None = None
        self._lock = InstanceLock(Path(str(path) + ".lock"))

    def open(self) -> None:
        if self._connection is not None:
            return
        self._lock.acquire()
        connection: sqlite3.Connection | None = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.path, isolation_level=None, timeout=2.0)
            connection.execute("PRAGMA busy_timeout = 2000")
            try:
                application_id = connection.execute("PRAGMA application_id").fetchone()[0]
                version = connection.execute("PRAGMA user_version").fetchone()[0]
                has_tables = connection.execute(
                    "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table'"
                ).fetchone()[0]
            except sqlite3.DatabaseError as error:
                raise DamagedLedgerError() from error
            if (
                application_id not in (0, APPLICATION_ID)
                or version not in (0, SCHEMA_VERSION)
                or (has_tables and (application_id == 0 or version == 0))
            ):
                raise ValueError("Not a compatible Personal Expense Manager ledger")
            if has_tables:
                try:
                    quick = connection.execute("PRAGMA quick_check").fetchall()
                    foreign_keys = connection.execute("PRAGMA foreign_key_check").fetchall()
                except sqlite3.DatabaseError as error:
                    raise DamagedLedgerError() from error
                if quick != [("ok",)] or foreign_keys:
                    raise DamagedLedgerError()
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA trusted_schema = OFF")
            connection.execute("PRAGMA journal_mode = DELETE")
            connection.execute("PRAGMA synchronous = EXTRA")
            if sys.platform == "darwin":
                connection.execute("PRAGMA fullfsync = ON")
            self._connection = connection
        except BaseException:
            if connection is not None:
                connection.close()
            self._lock.release()
            raise

    def connection(self) -> sqlite3.Connection:
        if self._connection is None:
            raise RuntimeError("Database is not open")
        return self._connection

    def initialise(self, currency: str = "USD") -> None:
        connection = self.connection()
        existing = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'book'"
        ).fetchone() is not None
        schema = files("pem").joinpath("schema.sql").read_text(encoding="utf-8")
        connection.executescript(schema)
        if currency not in CURRENCY_DECIMALS:
            raise ValueError("Unsupported currency")
        with self.tx() as transaction:
            transaction.execute(
                "INSERT OR IGNORE INTO book(id, currency, decimals, created_at_utc) VALUES (1, ?, ?, ?)",
                (currency, CURRENCY_DECIMALS[currency], datetime.now(UTC).isoformat()),
            )
            defaults = (
                ("EQUITY", "Opening balances", "opening balances"),
                ("EXPENSE", "Uncategorised spending", "uncategorised spending"),
                ("INCOME", "Uncategorised income", "uncategorised income"),
            )
            for kind, name, key in defaults:
                transaction.execute(
                    "INSERT OR IGNORE INTO account(kind, name, name_key, system) VALUES (?, ?, ?, 1)",
                    (kind, name, key),
                )
        if not existing:
            problems = self.book_check()
            if problems:
                raise RuntimeError("Ledger integrity check failed: " + "; ".join(problems))

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        connection = self.connection()
        try:
            connection.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as error:
            raise _write_error(error) from error
        try:
            yield connection
        except BaseException as error:
            connection.rollback()
            if isinstance(error, sqlite3.OperationalError):
                raise _write_error(error) from error
            raise
        if self.before_commit_delay:
            time.sleep(self.before_commit_delay)
        try:
            connection.commit()
        except BaseException as error:
            connection.rollback()
            if isinstance(error, sqlite3.OperationalError):
                raise _write_error(error) from error
            raise
        if self.after_commit_delay:
            time.sleep(self.after_commit_delay)

    def book_check(self) -> list[str]:
        return book_check(self.connection())

    def copy_to(self, destination_path: Path) -> None:
        """Copy this open ledger through SQLite, never through a live-file copy."""
        destination = sqlite3.connect(destination_path, isolation_level=None, timeout=2.0)
        try:
            destination.execute("PRAGMA journal_mode = DELETE")
            destination.execute("PRAGMA synchronous = EXTRA")
            self.connection().backup(destination)
        finally:
            destination.close()

    def restore_from(
        self,
        source: sqlite3.Connection,
        *,
        pages: int = 0,
        progress: Callable[[int, int, int], None] | None = None,
    ) -> None:
        """Probe destination locks for two seconds, then use SQLite's destination transaction."""
        connection = self.connection()
        with self.tx():
            pass
        if progress is None:
            source.backup(connection, pages=pages)
        else:
            source.backup(connection, pages=pages, progress=progress)

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None
        self._lock.release()

    def __enter__(self) -> Database:
        self.open()
        return self

    def __exit__(self, _type: object, _value: object, _traceback: object) -> None:
        self.close()
