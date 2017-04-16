from __future__ import annotations

import csv
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pem import repo
from pem.db import Database
from pem.importing import (
    CsvProfile,
    ImportDecision,
    ImportRequest,
    ImportService,
    ImportValidationError,
    fingerprint,
)
from pem.service import EntrySplit, LedgerService


class ImportTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.db = Database(self.root / "ledger.db")
        self.db.open()
        connection = self.db.connection()
        connection.execute("PRAGMA synchronous = OFF")
        try:
            self.db.initialise()
            self.ledger = LedgerService(self.db)
            self.cash = self.ledger.add_account("Cash", "ASSET")
            self.savings = self.ledger.add_account("Savings", "ASSET")
            self.food = self.ledger.add_account("Food", "EXPENSE")
        finally:
            # Only disposable fixture creation skips fsync; imports under test always use EXTRA.
            connection.execute("PRAGMA synchronous = EXTRA")
        self.imports = ImportService(self.db)
        self.profile = CsvProfile()

    def tearDown(self) -> None:
        self.db.close()
        self.temporary.cleanup()

    def csv_file(
        self,
        name: str,
        rows: list[tuple[str, str, str] | tuple[str, str, str, str]],
        encoding: str = "utf-8",
    ) -> Path:
        path = self.root / name
        with path.open("w", encoding=encoding, newline="") as stream:
            writer = csv.writer(stream)
            writer.writerows(rows)
        return path

    def referenced_profile(self) -> CsvProfile:
        return CsvProfile(reference_column=3)

    def transaction_count(self) -> int:
        return int(self.db.connection().execute("SELECT COUNT(*) FROM txn").fetchone()[0])

    def import_counts(self) -> tuple[int, int, int]:
        connection = self.db.connection()
        return tuple(
            int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in ("import_file", "import_row", "import_link")
        )

    def test_repeated_possible_matches_fingerprint_each_bank_row_once(self) -> None:
        self.ledger.save_entry(
            "2026-05-03", "Typed", "", [EntrySplit(self.cash.id, -100), EntrySplit(self.food.id, 100)]
        )
        statement = self.csv_file("matches.csv", [("2026-05-03", "-1.00", f"Shop {n}") for n in range(40)])
        with patch("pem.importing.fingerprint", wraps=fingerprint) as observed:
            preview = self.imports.preview_file(statement, self.cash.id, self.profile)
        self.assertEqual([row.status for row in preview.rows], ["POSSIBLE_MATCH"] * 40)
        self.assertEqual(observed.call_count, 40)

    def test_d1_same_file_twice_adds_zero(self) -> None:
        path = self.csv_file("same.csv", [("2026-05-03", "-12.34", "Coffee")])
        first = self.imports.import_file(path, self.cash.id, self.profile)
        second = self.imports.import_file(path, self.cash.id, self.profile)
        self.assertEqual((first.added, second.added), (1, 0))
        self.assertEqual(second.already_there, 1)
        self.assertEqual(self.transaction_count(), 1)
        self.assertEqual(self.db.book_check(), [])

    def test_d2_overlapping_files_in_either_order_have_same_ledger(self) -> None:
        outcomes = []
        for reverse in (False, True):
            with self.subTest(reverse=reverse), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                database = Database(root / "ledger.db")
                database.open()
                fixture_connection = database.connection()
                fixture_connection.execute("PRAGMA synchronous = OFF")
                try:
                    database.initialise()
                    ledger = LedgerService(database)
                    account = ledger.add_account("Cash", "ASSET")
                finally:
                    fixture_connection.execute("PRAGMA synchronous = EXTRA")
                service = ImportService(database)
                rows_a = [("2026-05-03", "-1.00", "A"), ("2026-05-04", "-2.00", "B")]
                rows_b = [("2026-05-04", "-2.00", "B"), ("2026-05-05", "-3.00", "C")]
                paths = []
                for name, rows in (("a.csv", rows_a), ("b.csv", rows_b)):
                    path = root / name
                    with path.open("w", encoding="utf-8", newline="") as stream:
                        csv.writer(stream).writerows(rows)
                    paths.append(path)
                if reverse:
                    paths.reverse()
                for path in paths:
                    service.import_file(path, account.id, CsvProfile())
                register = ledger.list_register(account.id)
                outcomes.append([(row.on_date, row.payee, row.amount) for row in register])
                self.assertEqual(len(register), 3)
                database.close()
        self.assertEqual(outcomes[0], outcomes[1])

    def test_d3_two_identical_rows_are_both_added_then_idempotent(self) -> None:
        row = ("2026-05-03", "-12.34", "Coffee")
        path = self.csv_file("two.csv", [row, row])
        first = self.imports.import_file(path, self.cash.id, self.profile)
        second = self.imports.import_file(path, self.cash.id, self.profile)
        self.assertEqual((first.added, second.added), (2, 0))
        self.assertEqual(self.transaction_count(), 2)

    def test_d4_overlap_with_two_copies_adds_only_missing_copy(self) -> None:
        row = ("2026-05-03", "-12.34", "Coffee")
        first = self.csv_file("one.csv", [row])
        second = self.csv_file("two.csv", [row, row])
        self.imports.import_file(first, self.cash.id, self.profile)
        receipt = self.imports.import_file(second, self.cash.id, self.profile)
        self.assertEqual((receipt.added, receipt.already_there), (1, 1))
        self.assertEqual(self.transaction_count(), 2)

    def test_d5_edited_recategorised_and_deleted_imports_never_return(self) -> None:
        for action, amount in (("re-date", "-12.34"), ("recategorise", "-23.45"), ("delete", "-34.56")):
            with self.subTest(action=action):
                path = self.csv_file(f"{action}.csv", [("2026-05-03", amount, action)])
                receipt = self.imports.import_file(path, self.cash.id, self.profile)
                transaction_id = receipt.transaction_ids[0]
                if action == "delete":
                    self.ledger.delete_entry(transaction_id)
                else:
                    details = self.ledger.get_entry(transaction_id)
                    splits = list(details.splits)
                    if action == "re-date":
                        details_date = "2026-06-09"
                    else:
                        details_date = details.on_date
                        splits[1] = EntrySplit(self.food.id, splits[1].amount, splits[1].memo)
                    self.ledger.save_entry(details_date, "User edit", details.note, splits, transaction_id)
                again = self.imports.import_file(path, self.cash.id, self.profile)
                self.assertEqual(again.added, 0)
                preview = self.imports.preview_file(path, self.cash.id, self.profile)
                self.assertEqual([row.status for row in preview.rows], ["ALREADY_IMPORTED"])
        self.assertEqual(self.db.book_check(), [])

    def test_d6_three_day_match_is_offered_but_four_days_is_not(self) -> None:
        self.ledger.add_two_split_entry("2026-05-01", "Typed", "", self.cash.id, self.food.id, 1234)
        near = self.csv_file("near.csv", [("2026-05-04", "-12.34", "Bank")])
        preview = self.imports.preview_file(near, self.cash.id, self.profile)
        self.assertEqual(preview.rows[0].status, "POSSIBLE_MATCH")
        self.assertEqual(preview.rows[0].candidates[0].transaction_id, 1)

        self.ledger.add_two_split_entry("2026-05-01", "Typed", "", self.savings.id, self.food.id, 1234)
        far = self.csv_file("far.csv", [("2026-05-05", "-12.34", "Bank")])
        far_preview = self.imports.preview_file(far, self.savings.id, self.profile)
        self.assertEqual(far_preview.rows[0].status, "NEW")
        self.assertEqual(far_preview.rows[0].candidates, ())

    def test_d7_bank_description_rewrite_is_a_question_not_a_silent_duplicate(self) -> None:
        original = self.csv_file("original.csv", [("2026-05-03", "-12.34", "Original text")])
        self.imports.import_file(original, self.cash.id, self.profile)
        revised = self.csv_file("revised.csv", [("2026-05-03", "-12.34", "Rewritten text")])
        preview = self.imports.preview_file(revised, self.cash.id, self.profile)
        self.assertEqual(preview.rows[0].status, "POSSIBLE_MATCH")
        self.assertEqual(self.transaction_count(), 1)
        linked = self.imports.import_file(
            revised,
            self.cash.id,
            self.profile,
            ImportRequest(decisions={1: ImportDecision("LINK", 1)}),
        )
        self.assertEqual((linked.added, linked.linked), (0, 1))
        self.assertEqual(self.transaction_count(), 1)

    def test_d8_same_row_in_two_accounts_is_kept_twice(self) -> None:
        path = self.csv_file("shared.csv", [("2026-05-03", "-12.34", "Coffee")])
        self.imports.import_file(path, self.cash.id, self.profile)
        self.imports.import_file(path, self.savings.id, self.profile)
        self.assertEqual(self.transaction_count(), 2)
        self.assertEqual(self.import_counts()[1], 2)

    def test_d9_control_without_occurrence_number_collapses_real_duplicates(self) -> None:
        from pem.importing import base_fingerprint, hash_fields, unreferenced_identity

        base = base_fingerprint("2026-05-03", -1234, "coffee")
        without_n = [hash_fields("row", base), hash_fields("row", base)]
        with_n = [unreferenced_identity(base, 1), unreferenced_identity(base, 2)]
        self.assertEqual(len(set(without_n)), 1)
        self.assertEqual(len(set(with_n)), 2)

    def test_d10_force_readd_referenced_revision_adds_second_link_then_stops(self) -> None:
        path = self.csv_file("reference.csv", [("2026-05-03", "-12.34", "Coffee", "BANK-REF")], encoding="utf-8")
        profile = self.referenced_profile()
        first = self.imports.import_file(path, self.cash.id, profile)
        forced = self.imports.import_file(path, self.cash.id, profile, ImportRequest(force_lines={1}))
        again = self.imports.import_file(path, self.cash.id, profile)
        self.assertEqual((first.added, forced.added, again.added), (1, 1, 0))
        self.assertEqual(self.import_counts(), (3, 1, 2))
        self.assertNotEqual(first.transaction_ids[0], forced.transaction_ids[0])

    def test_d11_force_readd_without_reference_uses_next_free_occurrence(self) -> None:
        path = self.csv_file("plain.csv", [("2026-05-03", "-12.34", "Coffee")])
        self.imports.import_file(path, self.cash.id, self.profile)
        forced = self.imports.import_file(path, self.cash.id, self.profile, ImportRequest(force_lines={1}))
        again = self.imports.import_file(path, self.cash.id, self.profile)
        self.assertEqual((forced.added, again.added), (1, 0))
        rows = self.db.connection().execute("SELECT identity_key FROM import_row ORDER BY id").fetchall()
        self.assertEqual(len(rows), 2)
        self.assertNotEqual(rows[0][0], rows[1][0])
        self.assertEqual(self.import_counts()[2], 2)

    def test_d12_reference_revisions_persist_add_link_and_leave_out_in_both_orders(self) -> None:
        variants = (
            ("date", ("2026-05-04", "-12.34", "Coffee", "REF")),
            ("amount", ("2026-05-03", "-12.35", "Coffee", "REF")),
            ("text", ("2026-05-03", "-12.34", "Changed", "REF")),
        )
        for (variant, revised_row), choice in zip(variants, ("ADD", "LINK", "LEFT_OUT"), strict=True):
            for reverse in (False, True):
                with (
                    self.subTest(variant=variant, choice=choice, reverse=reverse),
                    tempfile.TemporaryDirectory() as temp,
                ):
                    root = Path(temp)
                    database = Database(root / "ledger.db")
                    database.open()
                    fixture_connection = database.connection()
                    fixture_connection.execute("PRAGMA synchronous = OFF")
                    try:
                        database.initialise()
                        ledger = LedgerService(database)
                        account = ledger.add_account("Cash", "ASSET")
                    finally:
                        fixture_connection.execute("PRAGMA synchronous = EXTRA")
                    service = ImportService(database)
                    original_row = ("2026-05-03", "-12.34", "Coffee", "REF")
                    paths = []
                    for name, row in (("original.csv", original_row), ("revised.csv", revised_row)):
                        path = root / name
                        with path.open("w", encoding="utf-8", newline="") as stream:
                            csv.writer(stream).writerow(row)
                        paths.append(path)
                    if reverse:
                        paths.reverse()
                    first = service.import_file(paths[0], account.id, CsvProfile(reference_column=3))
                    preview = service.preview_file(paths[1], account.id, CsvProfile(reference_column=3))
                    self.assertEqual(preview.rows[0].status, "REFERENCE_CHANGED")
                    request = ImportRequest(
                        decisions={1: ImportDecision(choice, first.transaction_ids[0] if choice == "LINK" else None)}
                    )
                    second = service.import_file(paths[1], account.id, CsvProfile(reference_column=3), request)
                    self.assertEqual(second.added, 1 if choice == "ADD" else 0)
                    for path in paths:
                        repeated = service.import_file(path, account.id, CsvProfile(reference_column=3))
                        self.assertEqual(repeated.added, 0)
                        statuses = [
                            row.status
                            for row in service.preview_file(path, account.id, CsvProfile(reference_column=3)).rows
                        ]
                        self.assertEqual(statuses, ["ALREADY_IMPORTED"])
                    self.assertEqual(database.book_check(), [])
                    database.close()

    def test_d13_deleting_forced_link_keeps_observation_and_null_links(self) -> None:
        path = self.csv_file("reference.csv", [("2026-05-03", "-12.34", "Coffee", "REF")])
        profile = self.referenced_profile()
        first = self.imports.import_file(path, self.cash.id, profile)
        forced = self.imports.import_file(path, self.cash.id, profile, ImportRequest(force_lines={1}))
        self.ledger.delete_entry(first.transaction_ids[0])
        self.ledger.delete_entry(forced.transaction_ids[0])
        row = self.db.connection().execute("SELECT disposition FROM import_row").fetchone()
        links = self.db.connection().execute("SELECT txn_id FROM import_link ORDER BY id").fetchall()
        self.assertEqual(row[0], "LINKED")
        self.assertEqual(links, [(None,), (None,)])
        self.assertEqual(self.imports.import_file(path, self.cash.id, profile).added, 0)

    def test_d14_add_link_leave_choices_remain_idempotent_across_overlap(self) -> None:
        add = self.csv_file("add.csv", [("2026-05-03", "-1.00", "Add")])
        self.imports.import_file(add, self.cash.id, self.profile)

        self.ledger.add_two_split_entry("2026-05-03", "Typed", "", self.cash.id, self.food.id, 200)
        link = self.csv_file("link.csv", [("2026-05-03", "-2.00", "Bank link")])
        self.imports.import_file(
            link, self.cash.id, self.profile, ImportRequest(decisions={1: ImportDecision("LINK", 2)})
        )

        original = self.csv_file("original.csv", [("2026-05-03", "-3.00", "Original", "REF")])
        revised = self.csv_file("revised.csv", [("2026-05-03", "-3.01", "Original", "REF")])
        profile = self.referenced_profile()
        self.imports.import_file(original, self.cash.id, profile)
        self.imports.import_file(
            revised, self.cash.id, profile, ImportRequest(decisions={1: ImportDecision("LEFT_OUT")})
        )
        for path, current_profile in (
            (add, self.profile),
            (link, self.profile),
            (original, profile),
            (revised, profile),
        ):
            self.assertEqual(self.imports.import_file(path, self.cash.id, current_profile).added, 0)
        overlap = self.csv_file(
            "final-overlap.csv",
            [("2026-05-03", "-1.00", "Add"), ("2026-05-03", "-2.00", "Bank link")],
        )
        self.assertEqual(self.imports.import_file(overlap, self.cash.id, self.profile).added, 0)
        self.assertEqual(self.db.book_check(), [])

    def test_link_all_uses_nearest_dates_and_each_entry_only_once(self) -> None:
        self.ledger.add_two_split_entry("2026-05-01", "Typed one", "", self.cash.id, self.food.id, 500)
        self.ledger.add_two_split_entry("2026-05-02", "Typed two", "", self.cash.id, self.food.id, 500)
        path = self.csv_file(
            "link-all.csv",
            [("2026-05-03", "-5.00", "Bank later"), ("2026-05-02", "-5.00", "Bank nearer")],
        )
        receipt = self.imports.import_file(path, self.cash.id, self.profile, ImportRequest(link_all=True))
        self.assertEqual((receipt.added, receipt.linked), (0, 2))
        links = (
            self.db.connection()
            .execute(
                "SELECT r.first_line_no, l.txn_id FROM import_link l JOIN import_row r ON r.id = l.import_row_id "
                "ORDER BY r.first_line_no"
            )
            .fetchall()
        )
        self.assertEqual(links, [(1, 2), (2, 1)])
        self.assertEqual(self.imports.import_file(path, self.cash.id, self.profile).added, 0)

    def test_reference_bearing_duplicate_lines_add_only_one_observation(self) -> None:
        row = ("2026-05-03", "-12.34", "Coffee", "SAME-REF")
        path = self.csv_file("references.csv", [row, row])
        receipt = self.imports.import_file(path, self.cash.id, self.referenced_profile())
        self.assertEqual((receipt.added, receipt.already_there), (1, 1))
        self.assertEqual(self.import_counts(), (1, 1, 1))
        from pem.importing import hash_fields

        payload = self.db.connection().execute("SELECT payload_sha256 FROM import_row").fetchone()[0]
        self.assertEqual(payload, hash_fields("payload", "SAME-REF", "2026-05-03", "-1234", "coffee"))

    def test_exact_bank_decimals_sign_reversal_and_currency_places(self) -> None:
        cases = (
            ("KWD", "12,345", ",", "REVERSED", -12345),
            ("JPY", "123", ".", "AS_SIGNED", 123),
        )
        for currency, raw_amount, decimal_mark, sign_rule, expected in cases:
            with self.subTest(currency=currency), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                database = Database(root / "ledger.db")
                database.open()
                fixture_connection = database.connection()
                fixture_connection.execute("PRAGMA synchronous = OFF")
                try:
                    database.initialise(currency)
                    ledger = LedgerService(database)
                    account = ledger.add_account("Cash", "ASSET")
                finally:
                    fixture_connection.execute("PRAGMA synchronous = EXTRA")
                imports = ImportService(database)
                path = root / "exact.csv"
                path.write_text(f"2026-05-03;{raw_amount};Bank text\n", encoding="utf-8")
                profile = CsvProfile(delimiter=";", decimal_mark=decimal_mark, sign_rule=sign_rule)
                receipt = imports.import_file(path, account.id, profile)
                self.assertEqual(receipt.added, 1)
                self.assertEqual(ledger.list_register(account.id)[0].amount, expected)
                self.assertEqual(database.book_check(), [])
                database.close()

    def test_length_prefixed_identity_fields_cannot_run_together(self) -> None:
        from pem.importing import hash_fields

        self.assertNotEqual(hash_fields("row", "ab", "c"), hash_fields("row", "a", "bc"))

    def test_malformed_csv_rolls_back_then_can_leave_out_every_error(self) -> None:
        path = self.csv_file(
            "bad.csv",
            [
                ("2026-05-03", "-12.34", "Valid"),
                ("2026-02-30", "-1.00", "Bad date"),
                ("2026-05-03", "-1.00"),
                ("2026-05-03", "0.00", "Zero"),
                ("2026-05-03", "1.001", "Too precise"),
            ],
        )
        with self.assertRaises(ImportValidationError) as caught:
            self.imports.import_file(path, self.cash.id, self.profile)
        self.assertEqual(len(caught.exception.issues), 4)
        self.assertEqual(self.import_counts(), (0, 0, 0))
        self.assertEqual(self.transaction_count(), 0)
        receipt = self.imports.import_file(path, self.cash.id, self.profile, ImportRequest(leave_unreadable=True))
        self.assertEqual((receipt.added, receipt.left_out), (1, 4))
        self.assertEqual(self.db.book_check(), [])

    def test_wrong_encoding_names_line_and_other_encoding_succeeds(self) -> None:
        path = self.root / "cp1252.csv"
        path.write_bytes(b"2026-05-03,-12.34,Caf\xe9\n")
        with self.assertRaisesRegex(UnicodeError, "line 1"):
            self.imports.import_file(path, self.cash.id, self.profile)
        receipt = self.imports.import_file(path, self.cash.id, CsvProfile(encoding="cp1252"))
        self.assertEqual(receipt.added, 1)

    def test_first_seen_location_profile_and_decisions_survive_restart(self) -> None:
        first = self.csv_file("first.csv", [("2026-05-02", "-1.00", "Before"), ("2026-05-03", "-12.34", "Coffee")])
        overlap = self.csv_file("overlap.csv", [("2026-05-03", "-12.34", "Coffee")])
        self.imports.import_file(first, self.cash.id, self.profile)
        self.imports.import_file(overlap, self.cash.id, self.profile)
        self.db.close()
        self.db = Database(self.root / "ledger.db")
        self.db.open()
        self.db.initialise()
        self.ledger = LedgerService(self.db)
        self.imports = ImportService(self.db)
        row = (
            self.db.connection()
            .execute(
                "SELECT f.file_name, r.first_line_no FROM import_row r JOIN import_file f ON f.id = r.first_file_id "
                "WHERE r.first_line_no = 2"
            )
            .fetchone()
        )
        self.assertEqual(row, ("first.csv", 2))
        self.assertEqual(self.imports.get_import_profile(self.cash.id), self.profile)
        self.assertEqual(self.imports.import_file(overlap, self.cash.id, self.profile).added, 0)

    def test_external_write_lock_causes_plain_failure_without_partial_import(self) -> None:
        path = self.csv_file("locked.csv", [("2026-05-03", "-12.34", "Coffee")])
        external = sqlite3.connect(self.db.path, isolation_level=None, timeout=0)
        external.execute("BEGIN IMMEDIATE")
        try:
            with self.assertRaisesRegex(sqlite3.OperationalError, "locked"):
                self.imports.import_file(path, self.cash.id, self.profile)
        finally:
            external.rollback()
            external.close()
        self.assertEqual(self.import_counts(), (0, 0, 0))
        self.assertEqual(self.transaction_count(), 0)
        self.assertEqual(self.imports.import_file(path, self.cash.id, self.profile).added, 1)

    def test_injected_second_write_failure_rolls_back_file_rows_links_and_profile(self) -> None:
        path = self.csv_file("failure.csv", [("2026-05-03", "-1.00", "One"), ("2026-05-04", "-2.00", "Two")])
        original = repo.add_entry
        calls = 0

        def fail_second(*args: object, **kwargs: object) -> int:
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("injected private path and payee")
            return original(*args, **kwargs)

        with patch("pem.importing.repo.add_entry", side_effect=fail_second):
            with self.assertRaisesRegex(OSError, "injected"):
                self.imports.import_file(path, self.cash.id, self.profile)
        self.assertEqual(self.import_counts(), (0, 0, 0))
        self.assertEqual(self.transaction_count(), 0)
        self.assertIsNone(self.imports.get_import_profile(self.cash.id))
        self.assertEqual(self.db.book_check(), [])
        self.assertEqual(self.imports.import_file(path, self.cash.id, self.profile).added, 2)


if __name__ == "__main__":
    unittest.main()
