"""K1 child using the production database and service write path."""

from __future__ import annotations

import sys
import time
from pathlib import Path

from pem.db import Database
from pem.service import LedgerService


def check(path: Path) -> int:
    database = Database(path)
    try:
        database.open()
        problems = database.book_check()
        if problems:
            raise RuntimeError("Book check failed")
        print("CHECK_OK", flush=True)
    finally:
        database.close()
    return 0


def write(path: Path, ready: Path, payee: str) -> int:
    database = Database(path, before_commit_delay=0.15, after_commit_delay=0.15)
    try:
        database.open()
        database.initialise()
        service = LedgerService(database)
        accounts = {account.name: account for account in service.list_accounts()}
        if "Crash Cash" not in accounts:
            service.add_account("Crash Cash", "ASSET")
            service.add_account("Crash Expense", "EXPENSE")
            accounts = {account.name: account for account in service.list_accounts()}
        ready.write_text("ready", encoding="ascii")
        receipt = service.add_two_split_entry(
            "2026-05-03",
            payee,
            "K1",
            accounts["Crash Cash"].id,
            accounts["Crash Expense"].id,
            101,
        )
        print(f"ENTRY {receipt.transaction_id}", flush=True)
        time.sleep(0.15)
    finally:
        database.close()
    return 0


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[2] == "--check":
        return check(Path(sys.argv[1]))
    if len(sys.argv) != 4:
        raise SystemExit(2)
    return write(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])


if __name__ == "__main__":
    raise SystemExit(main())
