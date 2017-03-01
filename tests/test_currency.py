from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pem.currency_dialog import CURRENCIES
from pem.db import Database
from pem.domain import format_amount, parse_amount
from pem.service import LedgerService


class StartupCurrencyPrecisionTests(unittest.TestCase):
    def test_approved_choices_and_jpy_kwd_exact_minor_units(self) -> None:
        self.assertEqual(CURRENCIES, ("USD", "EUR", "GBP", "INR", "CAD", "AUD", "JPY", "KWD"))
        for currency, text, minor, rendered in (
            ("JPY", "123", 123, "123"),
            ("KWD", "1.234", 1234, "1.234"),
        ):
            with self.subTest(currency=currency), tempfile.TemporaryDirectory() as temporary:
                database = Database(Path(temporary) / "ledger.db")
                database.open()
                try:
                    database.initialise(currency)
                    ledger = LedgerService(database)
                    decimals = ledger.decimals()
                    amount = parse_amount(text, decimals)
                    self.assertEqual(amount, minor)
                    self.assertEqual(format_amount(amount, decimals), rendered)
                    cash = ledger.add_account("Cash", "ASSET")
                    category = ledger.add_account("Expense", "EXPENSE")
                    receipt = ledger.add_two_split_entry(
                        "2026-05-03", "Precision merchant", "", cash.id, category.id, amount
                    )
                    self.assertIn(rendered, receipt.message)
                    self.assertEqual(database.book_check(), [])
                finally:
                    database.close()
        with self.assertRaises(ValueError):
            parse_amount("1.00", 0)
        with self.assertRaises(ValueError):
            parse_amount("1.2345", 3)


if __name__ == "__main__":
    unittest.main()
