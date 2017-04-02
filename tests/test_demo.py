from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path

from pem.demo import CATEGORY_NAMES, SEED, create_sample
from pem.importing import CsvProfile, read_csv


class SyntheticDemoTests(unittest.TestCase):
    def test_population_bounds_modes_identical_purchases_book_check_and_restart(self) -> None:
        self.assertEqual(SEED, 20170102)
        setup_date = date(2026, 4, 15)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            sample = root / "sample.db"
            personal = root / "ledger.db"
            create_sample(sample, today=setup_date)
            from pem.db import Database

            database = Database(sample)
            database.open()
            try:
                connection = database.connection()
                own = connection.execute(
                    "SELECT name FROM account WHERE kind IN ('ASSET', 'LIABILITY') AND system = 0"
                ).fetchall()
                self.assertEqual(len(own), 4)
                categories = connection.execute(
                    "SELECT name FROM account WHERE kind = 'EXPENSE' AND system = 0 ORDER BY name_key"
                ).fetchall()
                self.assertEqual(len(categories), 18)
                self.assertEqual({row[0] for row in categories}, set(CATEGORY_NAMES))
                self.assertEqual(connection.execute("SELECT currency, decimals FROM book").fetchone(), ("USD", 2))
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM recurring").fetchone()[0], 3)
                self.assertEqual(
                    {row[0] for row in connection.execute("SELECT name FROM recurring")},
                    {"Rent", "Internet", "Gym membership"},
                )
                self.assertEqual(
                    {row[0] for row in connection.execute("SELECT DISTINCT rollover FROM budget")},
                    {"NONE", "SURPLUS", "ALL"},
                )
                bounds = connection.execute("SELECT MIN(on_date), MAX(on_date) FROM txn").fetchone()
                self.assertGreaterEqual(bounds[0], "2025-05-01")
                self.assertLessEqual(bounds[1], "2026-04-15")
                months = connection.execute("SELECT DISTINCT substr(on_date, 1, 7) FROM txn").fetchall()
                self.assertEqual(len(months), 12)
                identical = connection.execute(
                    "SELECT id FROM txn WHERE payee = 'Blue Bicycle Cafe' "
                    "AND note = 'Two genuine identical purchases' ORDER BY id"
                ).fetchall()
                self.assertEqual(len(identical), 2)
                self.assertNotEqual(identical[0][0], identical[1][0])
                self.assertEqual(database.book_check(), [])
                counts = tuple(
                    connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                    for table in ("account", "txn", "split", "budget", "recurring")
                )
            finally:
                database.close()
            self.assertFalse(personal.exists())

            create_sample(sample, today=setup_date)
            restarted = Database(sample)
            restarted.open()
            try:
                connection = restarted.connection()
                self.assertEqual(restarted.book_check(), [])
                self.assertEqual(
                    counts,
                    tuple(
                        connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                        for table in ("account", "txn", "split", "budget", "recurring")
                    ),
                )
            finally:
                restarted.close()

    def test_reusable_clean_overlapping_and_error_statements(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            create_sample(root / "sample.db", today=date(2026, 4, 15))
            profile = CsvProfile(reference_column=3)
            clean = read_csv(root / "sample-statements" / "sample-clean.csv", profile, 2)
            overlap = read_csv(root / "sample-statements" / "sample-overlapping.csv", profile, 2)
            errors = read_csv(root / "sample-statements" / "sample-with-errors.csv", profile, 2)
            self.assertEqual((len(clean.rows), clean.issues), (6, ()))
            self.assertEqual((len(overlap.rows), overlap.issues), (6, ()))
            self.assertEqual([row.reference for row in overlap.rows[:3]], [row.reference for row in clean.rows[:3]])
            self.assertEqual(len({row.reference for row in overlap.rows[3:]}), 3)
            self.assertEqual([issue.line for issue in errors.issues], [2, 3])
            self.assertEqual([row.line for row in errors.rows], [1, 4])
            self.assertEqual(errors.rows[-1].amount, -1125)


if __name__ == "__main__":
    unittest.main()
