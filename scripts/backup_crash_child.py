"""K4 child: kill during the actual SQLite restore or before its feedback."""

from __future__ import annotations

import sys
import time
from pathlib import Path

from pem.backup import BackupService, read_backup
from pem.db import Database


def main(arguments: list[str]) -> int:
    if len(arguments) != 4:
        print("usage: backup_crash_child DB BACKUP PASSWORD during|after_restore", flush=True)
        return 2
    database = Database(Path(arguments[0]))
    try:
        database.open()
        document = read_backup(Path(arguments[1]), arguments[2])
        phase = arguments[3]
        announced = False

        def progress(remaining: int, total: int) -> None:
            nonlocal announced
            if phase == "during" and not announced and 0 < remaining < total:
                announced = True
                print(f"RESTORE_PAGE {remaining} {total}", flush=True)
                time.sleep(30)

        BackupService(database, restore_pages=1, restore_progress=progress).restore(document)
        print("RESTORE_RETURNED", flush=True)
        if phase == "after_restore":
            time.sleep(30)
        print(f"RESTORED {document.entries}", flush=True)
        return 0
    except Exception as error:
        print(f"RESTORE_ERROR {type(error).__name__}", flush=True)
        return 1
    finally:
        database.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
