from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from pem.backup import BackupDocument
from pem.backup_worker import BackupFileWorker
from pem.charts import prepare_agg
from pem.db import Database
from pem.file_worker import CsvFileWorker
from pem.importing import CsvProfile, ImportValidationError
from pem.recurring import RecurringRuleInput, RuleSplit
from pem.report_worker import ReportFileWorker
from pem.reporting import ReportIOError
from pem.service import EntrySplit
from pem.worker import LedgerWorker


class SingleInstanceTests(unittest.TestCase):
    def test_second_database_owner_is_refused_and_lock_is_released(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ledger.db"
            first = Database(path)
            first.open()
            second = Database(path)
            with self.assertRaisesRegex(ValueError, "Already open"):
                second.open()
            first.close()
            second.open()
            second.close()
            lock_path = Path(str(path) + ".lock")
            self.assertTrue(lock_path.exists())
            self.assertEqual(lock_path.stat().st_size, 0)

    def test_second_process_is_refused_then_acquires_released_lock(self) -> None:
        child_code = (
            "import sys; from pathlib import Path; from pem.db import Database; "
            "db = Database(Path(sys.argv[1])); "
            "exec('try:\\n db.open()\\nexcept ValueError as error:\\n"
            ' assert "Already open" in str(error)\\n print("REFUSED")\\n'
            'else:\\n print("ACQUIRED")\\n db.close()\')'
        )
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "ledger.db"
            first = Database(path)
            first.open()
            refused = subprocess.run(
                [sys.executable, "-c", child_code, str(path)],
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(refused.stdout.strip(), "REFUSED")
            first.close()
            acquired = subprocess.run(
                [sys.executable, "-c", child_code, str(path)],
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(acquired.stdout.strip(), "ACQUIRED")


class PrivacyLoggingTests(unittest.TestCase):
    def test_worker_actions_and_failures_do_not_log_private_values(self) -> None:
        # Match the desktop startup sequence. Keep the worker deadline separate
        # from one-time font discovery and renderer imports on the main thread.
        prepare_agg()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "ledger-private-path-marker.db"
            worker = LedgerWorker(path)
            worker.start()
            file_worker = CsvFileWorker(path)
            file_worker.start()
            report_file_worker = ReportFileWorker(path)
            report_file_worker.start()
            backup_file_worker = BackupFileWorker(path)

            def success(_value: object) -> None:
                pass

            def failure(_error: Exception) -> None:
                pass

            def call(action: str, *arguments: object) -> object:
                worker.submit(action, *arguments, on_success=success, on_error=failure)
                response = worker.responses.get(timeout=5)
                self.assertIsNone(response.error)
                return response.result

            def call_error(action: str, *arguments: object) -> Exception:
                worker.submit(action, *arguments, on_success=success, on_error=failure)
                response = worker.responses.get(timeout=5)
                self.assertIsNotNone(response.error)
                return response.error

            def file_error(path: Path, report: object) -> Exception:
                report_file_worker.submit(path, report, on_success=success, on_error=failure)
                response = report_file_worker.responses.get(timeout=5)
                self.assertIsNotNone(response.error)
                return response.error

            try:
                cash = call("add_account", "Private Name Marker", "ASSET")
                duplicate = call_error("add_account", "Private Name Marker", "ASSET")
                self.assertIsInstance(duplicate, ValueError)
                category = call("add_account", "private-category-marker", "EXPENSE")
                unused = call("add_account", "private-delete-marker", "EXPENSE")
                call("list_accounts")
                call("list_account_choices")
                amount = 98_765_432
                entry = call(
                    "save_entry",
                    "2026-05-03",
                    "private-payee-marker",
                    "password-marker",
                    [
                        EntrySplit(cash.id, -amount, "private-source-memo-marker"),
                        EntrySplit(category.id, amount, "private-destination-memo-marker"),
                    ],
                )
                call("get_entry", entry.transaction_id)
                call("register_page", cash.id, 1, 200)
                call_error("get_entry", 999_999)
                call_error("register_page", cash.id, 0, 200)
                call_error(
                    "save_entry",
                    "private-invalid-date-marker",
                    "private-refused-payee-marker",
                    "private-refused-note-marker",
                    [EntrySplit(cash.id, -100), EntrySplit(category.id, 100)],
                )
                statement = root / "private-statement-marker.csv"
                statement.write_text(
                    "2026-05-04,-987654.32,private-bank-marker,private-reference-marker\n", encoding="utf-8"
                )
                import_profile = CsvProfile(reference_column=3)
                file_worker.submit(statement, import_profile, 2, on_success=success, on_error=failure)
                file_response = file_worker.responses.get(timeout=5)
                self.assertIsNone(file_response.error)
                self.assertIsNotNone(file_response.document)
                call("get_import_profile", cash.id)
                call("preview_import", file_response.document, cash.id, import_profile)
                call("commit_import", file_response.document, cash.id, import_profile)

                malformed = root / "private-malformed-marker.csv"
                malformed.write_text("not-a-date,-1.00,bad-private-marker\n", encoding="utf-8")
                file_worker.submit(malformed, CsvProfile(), 2, on_success=success, on_error=failure)
                malformed_response = file_worker.responses.get(timeout=5)
                self.assertIsNone(malformed_response.error)
                refused_import = call_error("commit_import", malformed_response.document, cash.id, CsvProfile())
                self.assertIsInstance(refused_import, ImportValidationError)
                file_worker.submit(
                    root / "private-missing-csv-marker.csv", CsvProfile(), 2, on_success=success, on_error=failure
                )
                missing_csv = file_worker.responses.get(timeout=5)
                self.assertIsNotNone(missing_csv.error)
                self.assertNotIn(str(root), str(missing_csv.error))

                extra = call("add_two_split_entry", "2026-05-05", "private-extra-marker", "", cash.id, category.id, 100)
                call("delete_entry", extra.transaction_id)
                call_error("delete_entry", 999_999)
                call("rename_account", cash.id, "private-renamed-marker")
                call_error("rename_account", category.id, "private-renamed-marker")
                call("archive_account", cash.id, True)
                call_error("archive_account", 999_999, True)
                call("archive_account", cash.id, False)
                call("delete_account", unused.id)
                call_error("delete_account", category.id)

                call("set_budget", category.id, "2026-05", 50_000, "ALL", "FROM_NOW")
                call("budget_for", category.id, "2026-05")
                call("month_rows", "2026-05")
                call_error("set_budget", category.id, "private-budget-month-marker", 100, "ALL", "FROM_NOW")
                call_error("budget_for", category.id, "private-budget-month-marker")
                call_error("month_rows", "private-budget-month-marker")

                splits = (RuleSplit(cash.id, -200), RuleSplit(category.id, 200, "private-rule-memo-marker"))
                rule = call(
                    "add_rule",
                    RecurringRuleInput(
                        "private-rule-name-marker",
                        "DAY",
                        1,
                        "2026-05-03",
                        False,
                        None,
                        "private-rule-payee-marker",
                        "private-rule-note-marker",
                        splits,
                    ),
                )
                call_error(
                    "add_rule",
                    RecurringRuleInput(
                        "private-rule-name-marker", "DAY", 1, "2026-05-03", False, None, "", "", splits
                    ),
                )
                call("update_amounts", rule.rule_id, "private-rule-new-payee-marker", "", splits)
                replacement = call(
                    "change_schedule",
                    rule.rule_id,
                    RecurringRuleInput(
                        "private-rule-replacement-marker",
                        "DAY",
                        1,
                        "2026-05-03",
                        False,
                        None,
                        "private-rule-payee-marker",
                        "",
                        splits,
                    ),
                )
                call("list_rules")
                call("rule_details", replacement.rule_id)
                call("due", date(2026, 5, 4))
                call("post_due", [(replacement.rule_id, 0)], date(2026, 5, 4))
                call("skip_due", [(replacement.rule_id, 1)], date(2026, 5, 4))
                call("end_rule", replacement.rule_id)
                call_error("update_amounts", replacement.rule_id, "private-ended-payee-marker", "", splits)
                call_error(
                    "change_schedule",
                    replacement.rule_id,
                    RecurringRuleInput(
                        "private-ended-rule-marker", "DAY", 1, "2026-05-03", False, None, "", "", splits
                    ),
                )
                call_error("end_rule", 999_999)
                call_error("rule_details", 999_999)
                call_error("due", date(2026, 5, 4), 1)
                call_error("post_due", [(replacement.rule_id, 2)], date(2026, 5, 4))
                call_error("skip_due", [(999_999, 0)], date(2026, 5, 4))

                report = call("monthly_report", "2026-05")
                call_error("monthly_report", "private-report-month-marker")
                report_file_worker.submit(
                    root / "private-report-path-marker.html", report, on_success=success, on_error=failure
                )
                report_response = report_file_worker.responses.get(timeout=5)
                self.assertIsNone(report_response.error)
                failed_report = root / "private-report-failure-marker.html"
                failed_report.write_text("previous report", encoding="utf-8")
                with patch(
                    "pem.reporting.os.replace", side_effect=OSError("private report OS marker")
                ):
                    report_error = file_error(failed_report, report)
                self.assertIsInstance(report_error, ReportIOError)
                self.assertNotIn(str(root), str(report_error))
                self.assertNotIn("private report OS marker", str(report_error))
                self.assertEqual(failed_report.read_text(encoding="utf-8"), "previous report")

                snapshot = call("backup_snapshot")
                backup_path = root / "private-backup-path-marker.pemb"
                backup_file_worker.start()
                backup_file_worker.submit_backup(
                    backup_path, snapshot, "password-marker-secret", on_success=success, on_error=failure
                )
                backup_response = backup_file_worker.responses.get(timeout=10)
                self.assertIsNone(backup_response.error)
                backup_file_worker.submit_read(
                    backup_path, "wrong-password-marker", on_success=success, on_error=failure
                )
                wrong_password = backup_file_worker.responses.get(timeout=10)
                self.assertIsNotNone(wrong_password.error)
                self.assertNotIn(str(root), str(wrong_password.error))
                self.assertNotIn("wrong-password-marker", str(wrong_password.error))
                backup_file_worker.submit_read(
                    root / "private-missing-backup-marker.pemb",
                    "password-marker-secret",
                    on_success=success,
                    on_error=failure,
                )
                missing_backup = backup_file_worker.responses.get(timeout=10)
                self.assertIsNotNone(missing_backup.error)
                self.assertNotIn(str(root), str(missing_backup.error))
                backup_file_worker.submit_read(
                    backup_path, "password-marker-secret", on_success=success, on_error=failure
                )
                read_response = backup_file_worker.responses.get(timeout=10)
                self.assertIsNone(read_response.error)
                invalid_restore = call_error("restore_backup", BackupDocument(b"not a ledger", 0))
                self.assertNotIn(str(root), str(invalid_restore))
                call("restore_backup", read_response.result)
                backup_file_worker.submit_delete_safety(
                    root / "ledger-before-restore.db", on_success=success, on_error=failure
                )
                deleted = backup_file_worker.responses.get(timeout=5)
                self.assertIsNone(deleted.error)
                backup_file_worker.submit_delete_safety(
                    root / "ledger-before-restore.db", on_success=success, on_error=failure
                )
                missing_safety = backup_file_worker.responses.get(timeout=5)
                self.assertIsNotNone(missing_safety.error)
                self.assertNotIn(str(root), str(missing_safety.error))
            finally:
                backup_file_worker.close()
                report_file_worker.close()
                file_worker.close()
                worker.close()
            log = (path.parent / "app.log").read_text(encoding="utf-8")
            for marker in (
                "Private Name Marker",
                "private-path-marker",
                str(root),
                "987654.32",
                "98765432",
                "password-marker",
                "private-payee-marker",
                "private-category-marker",
                "private-delete-marker",
                "private-renamed-marker",
                "private-source-memo-marker",
                "private-destination-memo-marker",
                "private-statement-marker",
                "private-malformed-marker",
                "private-report-path-marker",
                "private-backup-path-marker",
                "wrong-password-marker",
                "private-bank-marker",
                "private-reference-marker",
                "bad-private-marker",
            ):
                self.assertNotIn(marker, log)
            self.assertNotIn("private-", log)
            actions = (
                "add_account",
                "list_accounts",
                "list_account_choices",
                "save_entry",
                "add_two_split_entry",
                "get_entry",
                "delete_entry",
                "register_page",
                "read_csv",
                "get_import_profile",
                "preview_import",
                "commit_import",
                "rename_account",
                "archive_account",
                "delete_account",
                "set_budget",
                "budget_for",
                "month_rows",
                "add_rule",
                "update_amounts",
                "change_schedule",
                "list_rules",
                "rule_details",
                "due",
                "post_due",
                "skip_due",
                "end_rule",
                "monthly_report",
                "save_report",
                "backup_snapshot",
                "save_backup",
                "read_backup",
                "restore_backup",
                "delete_safety_copy",
            )
            error_actions = {
                "add_account",
                "save_entry",
                "get_entry",
                "delete_entry",
                "register_page",
                "read_csv",
                "commit_import",
                "rename_account",
                "archive_account",
                "delete_account",
                "set_budget",
                "budget_for",
                "month_rows",
                "add_rule",
                "update_amounts",
                "change_schedule",
                "rule_details",
                "due",
                "post_due",
                "skip_due",
                "end_rule",
                "monthly_report",
                "save_report",
                "read_backup",
                "restore_backup",
                "delete_safety_copy",
            }
            records = [json.loads(line) for line in log.splitlines()]
            outcomes = {(record["action"], record["result"]) for record in records}
            for action in actions:
                self.assertIn((action, "ok"), outcomes)
            for action in error_actions:
                self.assertIn((action, "error"), outcomes)
            self.assertIn('"error_type": "ValueError"', log)
            self.assertNotIn("Name in use", log)
            report_html = (root / "private-report-path-marker.html").read_text(encoding="utf-8")
            self.assertNotIn("password-marker", report_html)
            encrypted_backup = (root / "private-backup-path-marker.pemb").read_bytes()
            self.assertNotIn(b"password-marker", encrypted_backup)


if __name__ == "__main__":
    unittest.main()
