from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

from pem.__main__ import main
from pem.currency_dialog import CurrencyDialog
from pem.db import Database
from scripts.verification_shell import posix_shell

ROOT = Path(__file__).resolve().parent.parent


class CurrencyDialogTests(unittest.TestCase):
    def test_real_tk_choice_and_cancel(self) -> None:
        root = tk.Tk()
        try:
            choices: list[str] = []
            cancelled: list[bool] = []
            dialog = CurrencyDialog(root, choices.append, lambda: cancelled.append(True))
            dialog.selected.set(dialog.labels["JPY"])
            dialog.save()
            self.assertEqual(choices, ["JPY"])
            self.assertEqual(cancelled, [])

            kwd = CurrencyDialog(root, choices.append, lambda: cancelled.append(True))
            kwd.selected.set(kwd.labels["KWD"])
            kwd.window.focus_force()
            kwd.window.update()
            kwd.window.event_generate("<Return>")
            root.update()
            self.assertEqual(choices, ["JPY", "KWD"])

            cancelling = CurrencyDialog(root, choices.append, lambda: cancelled.append(True))
            cancelling.window.focus_force()
            cancelling.window.update()
            cancelling.window.event_generate("<Escape>")
            root.update()
            self.assertEqual(cancelled, [True])
            self.assertEqual(choices, ["JPY", "KWD"])
        finally:
            root.destroy()


class StartupIntegrationTests(unittest.TestCase):
    def run_main_to_ready(self, data_dir: Path) -> None:
        failures: list[str] = []

        def create_app(root: tk.Tk, worker: object, sample: bool, smoke: bool) -> object:
            del sample, smoke
            ledger_worker = worker
            ledger_worker.start()  # type: ignore[attr-defined]
            ledger_worker.submit(  # type: ignore[attr-defined]
                "list_accounts", on_success=lambda _accounts: None, on_error=lambda error: failures.append(str(error))
            )
            response = ledger_worker.responses.get(timeout=10)  # type: ignore[attr-defined]
            if response.error is not None:
                failures.append(str(response.error))
            ledger_worker.close()  # type: ignore[attr-defined]
            root.destroy()
            return object()

        with (
            patch("pem.ui.ExpenseManager", side_effect=create_app),
            patch.object(tk.Tk, "mainloop", new=lambda _root: None),
        ):
            self.assertEqual(main(["--data-dir", str(data_dir)]), 0)
        self.assertEqual(failures, [])

    def test_choice_precedes_creation_cancel_creates_nothing_and_reopen_does_not_ask(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary)
            cancelled_dir = data_dir / "cancelled"
            with (
                patch("tkinter.messagebox.askyesnocancel", return_value=True),
                patch("pem.currency_dialog.choose_currency", return_value=None),
                patch("pem.worker.LedgerWorker", side_effect=AssertionError("worker created after cancel")),
            ):
                self.assertEqual(main(["--data-dir", str(cancelled_dir)]), 1)
            self.assertFalse((cancelled_dir / "ledger.db").exists())
            self.assertFalse((cancelled_dir / "ledger.db.lock").exists())

            personal_dir = data_dir / "personal"
            with (
                patch("tkinter.messagebox.askyesnocancel", return_value=True) as welcome,
                patch("pem.currency_dialog.choose_currency", return_value="JPY") as currency,
            ):
                self.run_main_to_ready(personal_dir)
            welcome.assert_called_once()
            currency.assert_called_once()
            database = Database(personal_dir / "ledger.db")
            database.open()
            try:
                self.assertEqual(
                    database.connection().execute("SELECT currency, decimals FROM book").fetchone(), ("JPY", 0)
                )
            finally:
                database.close()

            with (
                patch("tkinter.messagebox.askyesnocancel", side_effect=AssertionError("asked to reopen")),
                patch("pem.currency_dialog.choose_currency", side_effect=AssertionError("currency asked to reopen")),
            ):
                self.run_main_to_ready(personal_dir)
            database = Database(personal_dir / "ledger.db")
            database.open()
            try:
                self.assertEqual(
                    database.connection().execute("SELECT currency, decimals FROM book").fetchone(), ("JPY", 0)
                )
                self.assertEqual(database.book_check(), [])
            finally:
                database.close()
            self.assertFalse((personal_dir / "sample.db").exists())

    def test_run_scripts_route_sample_and_personal_without_absolute_project_paths(self) -> None:
        windows = (ROOT / "run.bat").read_text(encoding="utf-8")
        self.assertIn('.venv\\Scripts\\python.exe -m pem --sample --data-dir "%PEM_DATA_DIR%"', windows)
        self.assertIn('.venv\\Scripts\\python.exe -m pem --data-dir "%PEM_DATA_DIR%"', windows)
        self.assertIn('if /i "%~1"=="sample"', windows)
        shell = posix_shell()
        self.assertTrue(Path(shell).is_file())
        with tempfile.TemporaryDirectory() as temporary:
            copied = Path(temporary) / "copied launchers"
            (copied / ".venv" / "bin").mkdir(parents=True)
            shutil.copy2(ROOT / "run.sh", copied / "run.sh")
            fake_python = copied / ".venv" / "bin" / "python"
            fake_python.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$PEM_TEST_ARGS"\n', encoding="utf-8")
            fake_python.chmod(0o755)
            for argument in ("sample", "personal"):
                with self.subTest(argument=argument):
                    output = copied / f"{argument}.txt"
                    environment = os.environ.copy()
                    environment["PEM_TEST_ARGS"] = str(output)
                    environment["PEM_DATA_DIR"] = str(copied / "data folder")
                    command = [shell, "run.sh"] + (["sample"] if argument == "sample" else [])
                    subprocess.run(command, cwd=copied, env=environment, check=True, timeout=10)
                    arguments = output.read_text(encoding="utf-8").splitlines()
                    self.assertEqual(arguments[:2], ["-m", "pem"])
                    self.assertEqual("--sample" in arguments, argument == "sample")
                    self.assertEqual(arguments[-2:], ["--data-dir", str(copied / "data folder")])


if __name__ == "__main__":
    unittest.main()
