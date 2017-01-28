from __future__ import annotations

import random
import unittest
from pathlib import Path

from pem.domain import format_amount, name_key, parse_amount


class MoneyTests(unittest.TestCase):
    def test_supported_decimal_places(self) -> None:
        cases = (
            ("0", 0, 0),
            ("123", 0, 123),
            ("-12.34", 2, -1234),
            ("1,234.56", 2, 123456),
            ("1,00,000.50", 2, 10000050),
            ("45", 2, 4500),
            ("1.2", 2, 120),
            ("1.2", 3, 1200),
            ("0.001", 3, 1),
            ("-9.876", 3, -9876),
        )
        for text, decimals, expected in cases:
            with self.subTest(text=text, decimals=decimals):
                self.assertEqual(parse_amount(text, decimals), expected)
                self.assertEqual(parse_amount(format_amount(expected, decimals), decimals), expected)

    def test_ten_thousand_seeded_round_trips(self) -> None:
        rng = random.Random(20170102)
        for decimals in (0, 2, 3):
            for _ in range(10_000):
                value = rng.randint(-999_999_999_999, 999_999_999_999)
                with self.subTest(decimals=decimals, value=value):
                    self.assertEqual(parse_amount(format_amount(value, decimals), decimals), value)

    def test_bad_amounts_are_refused_not_rounded(self) -> None:
        for text, decimals in (
            ("1.2", 0),
            ("1.234", 2),
            ("1.2345", 3),
            ("1,23", 2),
            ("12,345,67.00", 2),
            ("", 2),
            ("1.2.3", 2),
            ("45.", 2),
            ("$1", 2),
            ("1e2", 2),
        ):
            with self.subTest(text=text, decimals=decimals):
                with self.assertRaises(ValueError):
                    parse_amount(text, decimals)


class NameTests(unittest.TestCase):
    def test_name_key_is_stable_and_human_name_is_preserved(self) -> None:
        self.assertEqual(name_key("  Everyday\u00a0 CARD "), "everyday card")
        self.assertEqual(name_key("Ｇroceries"), "groceries")


class MoneySourceTests(unittest.TestCase):
    def test_forbidden_amount_operations_do_not_enter_production_code(self) -> None:
        root = Path(__file__).resolve().parent.parent / "pem"
        for path in root.rglob("*.py"):
            if path.name == "charts.py":
                continue
            source = path.read_text(encoding="utf-8")
            for forbidden in ("float(", "REAL", "round("):
                self.assertNotIn(forbidden, source, f"{forbidden} in {path.name}")


if __name__ == "__main__":
    unittest.main()
