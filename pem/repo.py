"""SQL queries. Transaction control belongs exclusively to pem.db."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import cast


@dataclass(frozen=True)
class AccountRow:
    id: int
    kind: str
    name: str
    system: bool
    archived: bool


@dataclass(frozen=True)
class RegisterRow:
    transaction_id: int
    on_date: str
    payee: str
    category: str
    amount: int
    running_balance: int
    origin: str


@dataclass(frozen=True)
class SplitRow:
    account_id: int
    amount: int
    memo: str


def add_account(connection: sqlite3.Connection, kind: str, name: str, key: str) -> AccountRow:
    cursor = connection.execute(
        "INSERT INTO account(kind, name, name_key) VALUES (?, ?, ?)",
        (kind, name, key),
    )
    if cursor.lastrowid is None:
        raise RuntimeError("SQLite did not return an account id")
    return AccountRow(cursor.lastrowid, kind, name, False, False)


def find_account(connection: sqlite3.Connection, account_id: int) -> AccountRow | None:
    row = connection.execute(
        "SELECT id, kind, name, system, archived FROM account WHERE id = ?", (account_id,)
    ).fetchone()
    return _account(row) if row is not None else None


def find_account_by_key(connection: sqlite3.Connection, key: str) -> AccountRow | None:
    row = connection.execute(
        "SELECT id, kind, name, system, archived FROM account WHERE name_key = ?", (key,)
    ).fetchone()
    return _account(row) if row is not None else None


def list_accounts(connection: sqlite3.Connection, include_archived: bool = True) -> list[AccountRow]:
    where = "" if include_archived else "WHERE archived = 0"
    rows = connection.execute(
        f"SELECT id, kind, name, system, archived FROM account {where} ORDER BY kind, name_key, id"
    ).fetchall()
    return [_account(row) for row in rows]


def _account(row: tuple[object, ...]) -> AccountRow:
    return AccountRow(cast(int, row[0]), str(row[1]), str(row[2]), bool(row[3]), bool(row[4]))


def rename_account(connection: sqlite3.Connection, account_id: int, name: str, key: str) -> None:
    connection.execute("UPDATE account SET name = ?, name_key = ? WHERE id = ?", (name, key, account_id))


def set_account_archived(connection: sqlite3.Connection, account_id: int, archived: bool) -> None:
    connection.execute("UPDATE account SET archived = ? WHERE id = ?", (int(archived), account_id))


def account_in_use(connection: sqlite3.Connection, account_id: int) -> bool:
    row = connection.execute("SELECT EXISTS(SELECT 1 FROM split WHERE account_id = ?)", (account_id,)).fetchone()
    return bool(row[0])


def delete_account(connection: sqlite3.Connection, account_id: int) -> None:
    connection.execute("DELETE FROM account WHERE id = ?", (account_id,))


def add_entry(
    connection: sqlite3.Connection,
    on_date: str,
    payee: str,
    note: str,
    splits: list[SplitRow],
    transaction_id: int | None = None,
    source: str = "TYPED",
) -> int:
    if transaction_id is None:
        cursor = connection.execute(
            "INSERT INTO txn(on_date, payee, note, source) VALUES (?, ?, ?, ?)",
            (on_date, payee, note, source),
        )
        transaction_id = cursor.lastrowid
        if transaction_id is None:
            raise RuntimeError("SQLite did not return a transaction id")
    else:
        connection.execute(
            "UPDATE txn SET on_date = ?, payee = ?, note = ? WHERE id = ?", (on_date, payee, note, transaction_id)
        )
        connection.execute("DELETE FROM split WHERE txn_id = ?", (transaction_id,))
    for position, split in enumerate(splits, start=1):
        connection.execute(
            "INSERT INTO split(txn_id, account_id, position, memo, amount) VALUES (?, ?, ?, ?, ?)",
            (transaction_id, split.account_id, position, split.memo, split.amount),
        )
    return transaction_id


def entry_header(connection: sqlite3.Connection, transaction_id: int) -> tuple[object, ...] | None:
    row = connection.execute(
        "SELECT id, on_date, payee, note, source FROM txn WHERE id = ?", (transaction_id,)
    ).fetchone()
    return cast(tuple[object, ...] | None, row)


def entry_splits(connection: sqlite3.Connection, transaction_id: int) -> list[SplitRow]:
    rows = connection.execute(
        "SELECT account_id, amount, memo FROM split WHERE txn_id = ? ORDER BY position", (transaction_id,)
    ).fetchall()
    return [SplitRow(int(row[0]), int(row[1]), str(row[2])) for row in rows]


def delete_entry(connection: sqlite3.Connection, transaction_id: int) -> None:
    connection.execute("DELETE FROM txn WHERE id = ?", (transaction_id,))


def statement_rows(connection: sqlite3.Connection, account_id: int, through: str) -> list[tuple[int, str, int]]:
    """One signed movement per journal entry, including repeated splits on the same account."""
    return [
        (int(row[0]), str(row[1]), int(row[2]))
        for row in connection.execute(
            """
            SELECT t.id, t.on_date, SUM(s.amount)
            FROM split AS s JOIN txn AS t ON t.id = s.txn_id
            WHERE s.account_id = ? AND t.on_date <= ?
            GROUP BY t.id, t.on_date ORDER BY t.on_date DESC, t.id DESC
            """,
            (account_id, through),
        )
    ]


def _register_rows(
    connection: sqlite3.Connection, account_id: int, limit: int | None = None, offset: int = 0
) -> list[RegisterRow]:
    # Bound the sort before computing balances. RANGE includes every split of
    # the final transaction, even when the page cuts it in two. The schema
    # allows at most 100 distinct positions per entry, hence 99 peers.
    prefix = -1 if limit is None else offset + limit + 99
    parameters = (account_id, prefix, -1 if limit is None else limit, offset)
    rows = connection.execute(
        """
        WITH ordered AS (
            SELECT t.id AS transaction_id, t.on_date, t.payee, t.split_count, t.source,
                   own_split.id AS split_id, own_split.amount
              FROM split AS own_split
              JOIN txn AS t ON t.id = own_split.txn_id
             WHERE own_split.account_id = ?
             ORDER BY t.on_date, t.id, own_split.id
             LIMIT ?
        ), paged AS (
            SELECT ordered.*,
                   SUM(amount) OVER (
                       ORDER BY on_date, transaction_id RANGE UNBOUNDED PRECEDING
                   ) AS running_balance
              FROM ordered
             ORDER BY on_date, transaction_id, split_id
             LIMIT ? OFFSET ?
        )
        SELECT p.transaction_id, p.on_date, p.payee,
               CASE WHEN p.split_count = 2 THEN
                   (SELECT other_account.name
                      FROM split AS other_split
                      JOIN account AS other_account ON other_account.id = other_split.account_id
                     WHERE other_split.txn_id = p.transaction_id AND other_split.id <> p.split_id
                     LIMIT 1)
               ELSE 'Split (' || p.split_count || ')' END,
               p.amount, p.running_balance,
               CASE WHEN p.source = 'IMPORT' THEN COALESCE(
                   (SELECT imported_file.file_name || ' line ' || imported_row.first_line_no
                      FROM import_link AS linked_import
                      JOIN import_row AS imported_row ON imported_row.id = linked_import.import_row_id
                      JOIN import_file AS imported_file ON imported_file.id = imported_row.first_file_id
                     WHERE linked_import.txn_id = p.transaction_id
                     ORDER BY linked_import.id
                     LIMIT 1), 'import')
               WHEN p.source = 'RECURRING' THEN COALESCE(
                   (SELECT recurring_rule.name || ', recurring'
                      FROM recurring_done AS completed_occurrence
                      JOIN recurring AS recurring_rule ON recurring_rule.id = completed_occurrence.rule_id
                     WHERE completed_occurrence.txn_id = p.transaction_id
                     LIMIT 1), 'recurring')
               ELSE lower(p.source) END
          FROM paged AS p
         ORDER BY p.on_date, p.transaction_id, p.split_id
        """,
        parameters,
    ).fetchall()
    return [
        RegisterRow(
            transaction_id=int(row[0]),
            on_date=str(row[1]),
            payee=str(row[2]),
            category=str(row[3]),
            amount=int(row[4]),
            running_balance=int(row[5]),
            origin=str(row[6]),
        )
        for row in rows
    ]


def list_register(connection: sqlite3.Connection, account_id: int) -> list[RegisterRow]:
    return _register_rows(connection, account_id)


def register_count(connection: sqlite3.Connection, account_id: int) -> int:
    return int(connection.execute("SELECT COUNT(*) FROM split WHERE account_id = ?", (account_id,)).fetchone()[0])


def register_page(connection: sqlite3.Connection, account_id: int, page: int, page_size: int) -> list[RegisterRow]:
    return _register_rows(connection, account_id, page_size, (page - 1) * page_size)


@dataclass(frozen=True)
class ImportProfileRow:
    account_id: int
    delimiter: str
    encoding: str
    date_column: int
    amount_column: int
    text_column: int
    reference_column: int | None
    date_format: str
    decimal_mark: str
    sign_rule: str
    has_header: bool


@dataclass(frozen=True)
class ImportObservedRow:
    id: int
    account_id: int
    key: str
    identity_key: str
    payload_sha256: str
    first_file_id: int
    first_line_no: int
    bank_date: str
    bank_amount: int
    bank_text: str
    disposition: str


@dataclass(frozen=True)
class ImportCandidateRow:
    transaction_id: int
    on_date: str
    payee: str
    source: str


def get_import_profile(connection: sqlite3.Connection, account_id: int) -> ImportProfileRow | None:
    row = connection.execute(
        """
        SELECT account_id, delimiter, encoding, date_column, amount_column, text_column,
               reference_column, date_format, decimal_mark, sign_rule, has_header
          FROM import_profile WHERE account_id = ?
        """,
        (account_id,),
    ).fetchone()
    if row is None:
        return None
    return ImportProfileRow(
        int(row[0]),
        str(row[1]),
        str(row[2]),
        int(row[3]),
        int(row[4]),
        int(row[5]),
        int(row[6]) if row[6] is not None else None,
        str(row[7]),
        str(row[8]),
        str(row[9]),
        bool(row[10]),
    )


def upsert_import_profile(connection: sqlite3.Connection, profile: ImportProfileRow) -> None:
    connection.execute(
        """
        INSERT INTO import_profile(
            account_id, delimiter, encoding, date_column, amount_column, text_column,
            reference_column, date_format, decimal_mark, sign_rule, has_header
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(account_id) DO UPDATE SET
            delimiter = excluded.delimiter,
            encoding = excluded.encoding,
            date_column = excluded.date_column,
            amount_column = excluded.amount_column,
            text_column = excluded.text_column,
            reference_column = excluded.reference_column,
            date_format = excluded.date_format,
            decimal_mark = excluded.decimal_mark,
            sign_rule = excluded.sign_rule,
            has_header = excluded.has_header
        """,
        (
            profile.account_id,
            profile.delimiter,
            profile.encoding,
            profile.date_column,
            profile.amount_column,
            profile.text_column,
            profile.reference_column,
            profile.date_format,
            profile.decimal_mark,
            profile.sign_rule,
            int(profile.has_header),
        ),
    )


def add_import_file(
    connection: sqlite3.Connection, account_id: int, file_name: str, sha256: str, imported_at_utc: str, rows_added: int
) -> int:
    cursor = connection.execute(
        "INSERT INTO import_file(account_id, file_name, sha256, imported_at_utc, rows_added) VALUES (?, ?, ?, ?, ?)",
        (account_id, file_name, sha256, imported_at_utc, rows_added),
    )
    if cursor.lastrowid is None:
        raise RuntimeError("SQLite did not return an import file id")
    return cursor.lastrowid


def _import_observed(row: tuple[object, ...]) -> ImportObservedRow:
    return ImportObservedRow(
        cast(int, row[0]),
        cast(int, row[1]),
        str(row[2]),
        str(row[3]),
        str(row[4]),
        cast(int, row[5]),
        cast(int, row[6]),
        str(row[7]),
        cast(int, row[8]),
        str(row[9]),
        str(row[10]),
    )


_IMPORT_OBSERVED_COLUMNS = (
    "id, account_id, key, identity_key, payload_sha256, first_file_id, first_line_no, "
    "bank_date, bank_amount, bank_text, disposition"
)


def find_import_row(connection: sqlite3.Connection, account_id: int, key: str) -> ImportObservedRow | None:
    row = connection.execute(
        f"SELECT {_IMPORT_OBSERVED_COLUMNS} FROM import_row WHERE account_id = ? AND key = ?",
        (account_id, key),
    ).fetchone()
    return _import_observed(row) if row is not None else None


def import_identity_rows(connection: sqlite3.Connection, account_id: int, identity_key: str) -> list[ImportObservedRow]:
    rows = connection.execute(
        f"SELECT {_IMPORT_OBSERVED_COLUMNS} FROM import_row WHERE account_id = ? AND identity_key = ? ORDER BY id",
        (account_id, identity_key),
    ).fetchall()
    return [_import_observed(row) for row in rows]


def add_import_row(
    connection: sqlite3.Connection,
    account_id: int,
    key: str,
    identity_key: str,
    payload_sha256: str,
    first_file_id: int,
    first_line_no: int,
    bank_date: str,
    bank_amount: int,
    bank_text: str,
    disposition: str,
) -> int:
    cursor = connection.execute(
        """
        INSERT INTO import_row(
            account_id, key, identity_key, payload_sha256, first_file_id, first_line_no,
            bank_date, bank_amount, bank_text, disposition
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            account_id,
            key,
            identity_key,
            payload_sha256,
            first_file_id,
            first_line_no,
            bank_date,
            bank_amount,
            bank_text,
            disposition,
        ),
    )
    if cursor.lastrowid is None:
        raise RuntimeError("SQLite did not return an import row id")
    return cursor.lastrowid


def set_import_disposition(connection: sqlite3.Connection, import_row_id: int, disposition: str) -> None:
    connection.execute("UPDATE import_row SET disposition = ? WHERE id = ?", (disposition, import_row_id))


def add_import_link(connection: sqlite3.Connection, import_row_id: int, transaction_id: int) -> int:
    cursor = connection.execute(
        "INSERT INTO import_link(import_row_id, txn_id) VALUES (?, ?)", (import_row_id, transaction_id)
    )
    if cursor.lastrowid is None:
        raise RuntimeError("SQLite did not return an import link id")
    return cursor.lastrowid


def import_candidate_rows(
    connection: sqlite3.Connection, account_id: int, amount: int, on_date: str
) -> list[ImportCandidateRow]:
    rows = connection.execute(
        """
        SELECT t.id, t.on_date, t.payee, t.source
          FROM txn AS t
          JOIN split AS own_split ON own_split.txn_id = t.id
         WHERE own_split.account_id = ? AND own_split.amount = ?
           AND date(t.on_date) BETWEEN date(?, '-3 days') AND date(?, '+3 days')
         ORDER BY abs(julianday(t.on_date) - julianday(?)), t.id
        """,
        (account_id, amount, on_date, on_date, on_date),
    ).fetchall()
    return [ImportCandidateRow(int(row[0]), str(row[1]), str(row[2]), str(row[3])) for row in rows]


def transaction_import_keys(connection: sqlite3.Connection, transaction_id: int) -> set[str]:
    rows = connection.execute(
        """
        SELECT observed.key FROM import_link AS linked
          JOIN import_row AS observed ON observed.id = linked.import_row_id
         WHERE linked.txn_id = ?
        """,
        (transaction_id,),
    ).fetchall()
    return {str(row[0]) for row in rows}


def identity_link_candidates(
    connection: sqlite3.Connection, account_id: int, identity_key: str, on_date: str
) -> list[ImportCandidateRow]:
    rows = connection.execute(
        """
        SELECT t.id, t.on_date, t.payee, t.source
          FROM import_row AS observed
          JOIN import_link AS linked ON linked.import_row_id = observed.id
          JOIN txn AS t ON t.id = linked.txn_id
         WHERE observed.account_id = ? AND observed.identity_key = ?
         GROUP BY t.id
         ORDER BY abs(julianday(t.on_date) - julianday(?)), t.id
        """,
        (account_id, identity_key, on_date),
    ).fetchall()
    return [ImportCandidateRow(int(row[0]), str(row[1]), str(row[2]), str(row[3])) for row in rows]


@dataclass(frozen=True)
class RecurringRuleRow:
    id: int
    name: str
    name_key: str
    unit: str
    every: int
    anchor: str
    month_end: bool
    until: str | None
    payee: str
    note: str
    ended: bool


def add_recurring_rule(
    connection: sqlite3.Connection,
    name: str,
    key: str,
    unit: str,
    every: int,
    anchor: str,
    month_end: bool,
    until: str | None,
    payee: str,
    note: str,
) -> int:
    cursor = connection.execute(
        """
        INSERT INTO recurring(name, name_key, unit, every, anchor, month_end, until, payee, note)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (name, key, unit, every, anchor, int(month_end), until, payee, note),
    )
    if cursor.lastrowid is None:
        raise RuntimeError("SQLite did not return a recurring rule id")
    return cursor.lastrowid


def _recurring_rule(row: tuple[object, ...]) -> RecurringRuleRow:
    return RecurringRuleRow(
        cast(int, row[0]),
        str(row[1]),
        str(row[2]),
        str(row[3]),
        cast(int, row[4]),
        str(row[5]),
        bool(row[6]),
        str(row[7]) if row[7] is not None else None,
        str(row[8]),
        str(row[9]),
        bool(row[10]),
    )


_RECURRING_COLUMNS = "id, name, name_key, unit, every, anchor, month_end, until, payee, note, ended"


def find_recurring_rule(connection: sqlite3.Connection, rule_id: int) -> RecurringRuleRow | None:
    row = connection.execute(f"SELECT {_RECURRING_COLUMNS} FROM recurring WHERE id = ?", (rule_id,)).fetchone()
    return _recurring_rule(row) if row is not None else None


def list_recurring_rules(connection: sqlite3.Connection, active_only: bool = False) -> list[RecurringRuleRow]:
    where = "WHERE ended = 0" if active_only else ""
    rows = connection.execute(f"SELECT {_RECURRING_COLUMNS} FROM recurring {where} ORDER BY name_key, id").fetchall()
    return [_recurring_rule(row) for row in rows]


def update_recurring_amounts(
    connection: sqlite3.Connection, rule_id: int, payee: str, note: str, splits: list[SplitRow]
) -> None:
    connection.execute("UPDATE recurring SET payee = ?, note = ? WHERE id = ?", (payee, note, rule_id))
    connection.execute("DELETE FROM recurring_split WHERE rule_id = ?", (rule_id,))
    for position, split in enumerate(splits, start=1):
        connection.execute(
            "INSERT INTO recurring_split(rule_id, position, account_id, memo, amount) VALUES (?, ?, ?, ?, ?)",
            (rule_id, position, split.account_id, split.memo, split.amount),
        )


def recurring_splits(connection: sqlite3.Connection, rule_id: int) -> list[SplitRow]:
    rows = connection.execute(
        "SELECT account_id, amount, memo FROM recurring_split WHERE rule_id = ? ORDER BY position", (rule_id,)
    ).fetchall()
    return [SplitRow(cast(int, row[0]), cast(int, row[1]), str(row[2])) for row in rows]


def set_recurring_ended(connection: sqlite3.Connection, rule_id: int, ended: bool = True) -> None:
    connection.execute("UPDATE recurring SET ended = ? WHERE id = ?", (int(ended), rule_id))


def recurring_done_keys(connection: sqlite3.Connection, rule_id: int) -> set[int]:
    rows = connection.execute("SELECT k FROM recurring_done WHERE rule_id = ?", (rule_id,)).fetchall()
    return {cast(int, row[0]) for row in rows}


def recurring_done_exists(connection: sqlite3.Connection, rule_id: int, k: int) -> bool:
    row = connection.execute(
        "SELECT EXISTS(SELECT 1 FROM recurring_done WHERE rule_id = ? AND k = ?)", (rule_id, k)
    ).fetchone()
    return bool(row[0])


def add_recurring_done(
    connection: sqlite3.Connection, rule_id: int, k: int, due_on: str, state: str, transaction_id: int | None
) -> None:
    connection.execute(
        "INSERT INTO recurring_done(rule_id, k, due_on, state, txn_id) VALUES (?, ?, ?, ?, ?)",
        (rule_id, k, due_on, state, transaction_id),
    )


@dataclass(frozen=True)
class BudgetRow:
    category_id: int
    from_month: str
    amount: int | None
    rollover: str | None


def upsert_budget(
    connection: sqlite3.Connection, category_id: int, month: str, amount: int | None, mode: str | None
) -> None:
    connection.execute(
        """
        INSERT INTO budget(category_id, from_month, amount, rollover) VALUES (?, ?, ?, ?)
        ON CONFLICT(category_id, from_month) DO UPDATE SET
            amount = excluded.amount, rollover = excluded.rollover
        """,
        (category_id, month, amount, mode),
    )


def budget_rows(connection: sqlite3.Connection, category_id: int, through_month: str) -> list[BudgetRow]:
    rows = connection.execute(
        "SELECT category_id, from_month, amount, rollover FROM budget WHERE category_id = ? AND from_month <= ? "
        "ORDER BY from_month",
        (category_id, through_month),
    ).fetchall()
    return [
        BudgetRow(
            cast(int, row[0]),
            str(row[1]),
            cast(int, row[2]) if row[2] is not None else None,
            str(row[3]) if row[3] is not None else None,
        )
        for row in rows
    ]


def effective_budget(connection: sqlite3.Connection, category_id: int, before_month: str) -> BudgetRow | None:
    row = connection.execute(
        "SELECT category_id, from_month, amount, rollover FROM budget "
        "WHERE category_id = ? AND from_month < ? ORDER BY from_month DESC LIMIT 1",
        (category_id, before_month),
    ).fetchone()
    if row is None:
        return None
    return BudgetRow(
        cast(int, row[0]),
        str(row[1]),
        cast(int, row[2]) if row[2] is not None else None,
        str(row[3]) if row[3] is not None else None,
    )


def category_spending(connection: sqlite3.Connection, category_id: int, month: str) -> int:
    row = connection.execute(
        """
        SELECT COALESCE(SUM(s.amount), 0) FROM split AS s
          JOIN txn AS t ON t.id = s.txn_id
         WHERE s.account_id = ? AND t.on_date >= date(? || '-01')
           AND t.on_date < date(? || '-01', '+1 month')
        """,
        (category_id, month, month),
    ).fetchone()
    return cast(int, row[0])


def book_metadata(connection: sqlite3.Connection) -> tuple[str, int]:
    row = connection.execute("SELECT currency, decimals FROM book WHERE id = 1").fetchone()
    if row is None:
        raise RuntimeError("Ledger has not been initialised")
    return str(row[0]), int(row[1])


def report_account_sums(
    connection: sqlite3.Connection, first: str, last: str
) -> list[tuple[AccountRow, int, int, int]]:
    rows = connection.execute(
        """
        SELECT a.id, a.kind, a.name, a.name_key, a.system, a.archived,
               COALESCE(SUM(CASE WHEN t.on_date < ? THEN s.amount ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN t.on_date <= ? THEN s.amount ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN t.on_date BETWEEN ? AND ? THEN s.amount ELSE 0 END), 0)
          FROM account AS a
          LEFT JOIN split AS s ON s.account_id = a.id
          LEFT JOIN txn AS t ON t.id = s.txn_id
         GROUP BY a.id, a.kind, a.name, a.name_key, a.system, a.archived
         ORDER BY a.name_key, a.id
        """,
        (first, last, first, last),
    ).fetchall()
    return [
        (
            AccountRow(int(row[0]), str(row[1]), str(row[2]), bool(row[4]), bool(row[5])),
            int(row[6]),
            int(row[7]),
            int(row[8]),
        )
        for row in rows
    ]


def report_history_sums(connection: sqlite3.Connection, first: str, last: str) -> list[tuple[str, int, int]]:
    rows = connection.execute(
        """
        SELECT substr(t.on_date, 1, 7),
               COALESCE(SUM(CASE WHEN a.kind = 'INCOME' THEN -s.amount ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN a.kind = 'EXPENSE' THEN s.amount ELSE 0 END), 0)
          FROM txn AS t
          JOIN split AS s ON s.txn_id = t.id
          JOIN account AS a ON a.id = s.account_id
         WHERE t.on_date BETWEEN ? AND ? AND a.kind IN ('INCOME', 'EXPENSE')
         GROUP BY substr(t.on_date, 1, 7)
         ORDER BY substr(t.on_date, 1, 7)
        """,
        (first, last),
    ).fetchall()
    return [(str(row[0]), int(row[1]), int(row[2])) for row in rows]


def all_budget_rows(connection: sqlite3.Connection, through_month: str) -> list[BudgetRow]:
    rows = connection.execute(
        "SELECT category_id, from_month, amount, rollover FROM budget WHERE from_month <= ? "
        "ORDER BY category_id, from_month",
        (through_month,),
    ).fetchall()
    return [BudgetRow(int(row[0]), str(row[1]), cast(int | None, row[2]), cast(str | None, row[3])) for row in rows]


def category_spending_range(connection: sqlite3.Connection, first: str, last: str) -> list[tuple[int, str, int]]:
    rows = connection.execute(
        """
        SELECT a.id, substr(t.on_date, 1, 7), COALESCE(SUM(s.amount), 0)
          FROM account AS a
          JOIN split AS s ON s.account_id = a.id
          JOIN txn AS t ON t.id = s.txn_id
         WHERE a.kind = 'EXPENSE' AND t.on_date BETWEEN ? AND ?
         GROUP BY a.id, substr(t.on_date, 1, 7)
         ORDER BY a.id, substr(t.on_date, 1, 7)
        """,
        (first, last),
    ).fetchall()
    return [(int(row[0]), str(row[1]), int(row[2])) for row in rows]
