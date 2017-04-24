"""Child-process driver for K2/K3/K5; success is printed only after COMMIT returns."""

from __future__ import annotations

import sys
from pathlib import Path

from pem.db import Database
from pem.importing import CsvProfile, ImportService
from pem.service import LedgerService


def main(arguments: list[str]) -> int:
    if len(arguments) != 4:
        print("usage: import_crash_child DB CSV during|after_commit DELETE|OFF", flush=True)
        return 2
    database_path = Path(arguments[0])
    csv_path = Path(arguments[1])
    phase = arguments[2]
    journal_mode = arguments[3]
    database = Database(database_path, after_commit_delay=8.0 if phase == "after_commit" else 0)
    try:
        database.open()
        database.initialise()
        ledger = LedgerService(database)
        account = next((row for row in ledger.list_accounts() if row.name == "Cash"), None)
        if account is None:
            account = ledger.add_account("Cash", "ASSET")
        if journal_mode == "OFF":
            database.connection().execute("PRAGMA journal_mode = OFF")
        imports = ImportService(database, row_delay=0.05 if phase == "during" else 0)
        print("IMPORT_BEGIN", flush=True)
        receipt = imports.import_file(csv_path, account.id, CsvProfile(has_header=True))
        print(f"IMPORTED {receipt.added}", flush=True)
        return 0
    except Exception as error:
        print(f"IMPORT_ERROR {type(error).__name__}", flush=True)
        return 1
    finally:
        database.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
