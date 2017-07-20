"""Application entry point and offline sample creation."""

from __future__ import annotations

import argparse
import ctypes
import sys
from pathlib import Path

from pem.demo import create_sample


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Personal Expense Manager")
    parser.add_argument("--data-dir", type=Path, default=Path(".runtime"))
    parser.add_argument("--sample", action="store_true")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--init-sample", action="store_true")
    options = parser.parse_args(arguments)
    data_dir = options.data_dir
    if options.init_sample:
        create_sample(data_dir / "sample.db")
        return 0
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except AttributeError, OSError:
            pass
    import tkinter as tk
    from tkinter import messagebox

    from pem.currency_dialog import choose_currency
    from pem.ui import ExpenseManager
    from pem.worker import LedgerWorker

    sample = options.sample
    database_path = data_dir / ("sample.db" if sample else "ledger.db")
    currency = "USD"
    root = tk.Tk()
    if not options.smoke and not sample and not database_path.exists():
        choice = messagebox.askyesnocancel(
            "Welcome",
            "Start your own ledger?\n\nYes: start my ledger\nNo: look around with sample data\nCancel: quit",
            parent=root,
        )
        if choice is None:
            root.destroy()
            return 1
        if choice:
            selected_currency = choose_currency(root)
            if selected_currency is None:
                root.destroy()
                return 1
            currency = selected_currency
        else:
            sample = True
            database_path = data_dir / "sample.db"
            if not database_path.exists():
                root.destroy()
                create_sample(database_path)
                root = tk.Tk()
    worker = LedgerWorker(database_path, currency=currency)
    ExpenseManager(root, worker, sample=sample, smoke=options.smoke)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
