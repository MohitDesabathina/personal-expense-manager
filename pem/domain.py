"""Pure domain rules for Personal Expense Manager."""

from __future__ import annotations

import re
import unicodedata
from datetime import date

CURRENCY_DECIMALS = {
    "USD": 2,
    "EUR": 2,
    "GBP": 2,
    "INR": 2,
    "CAD": 2,
    "AUD": 2,
    "JPY": 0,
    "KWD": 3,
}
MAX_MINOR_UNITS = 999_999_999_999
_PLAIN_INTEGER = re.compile(r"[0-9]+")
_WESTERN_INTEGER = re.compile(r"[0-9]{1,3}(?:,[0-9]{3})+")
_INDIAN_INTEGER = re.compile(r"[0-9]{1,3}(?:,[0-9]{2})+,[0-9]{3}")


def parse_amount(text: str, decimals: int) -> int:
    """Parse an exact decimal amount into signed minor units."""
    if decimals not in (0, 2, 3):
        raise ValueError("Unsupported decimal places")
    if text != text.strip() or not text:
        raise ValueError("Enter an amount")
    negative = text.startswith("-")
    unsigned = text[1:] if negative else text
    if not unsigned or unsigned.startswith("+"):
        raise ValueError("Enter an amount")
    pieces = unsigned.split(".")
    if len(pieces) > 2 or (decimals == 0 and len(pieces) != 1):
        raise ValueError("Enter a valid amount")
    integer_text = pieces[0]
    fraction = pieces[1] if len(pieces) == 2 else ""
    if not (
        _PLAIN_INTEGER.fullmatch(integer_text)
        or _WESTERN_INTEGER.fullmatch(integer_text)
        or _INDIAN_INTEGER.fullmatch(integer_text)
    ):
        raise ValueError("Use valid comma groups")
    if len(pieces) == 2 and not fraction:
        raise ValueError("Enter digits after the decimal mark")
    if len(fraction) > decimals:
        raise ValueError(f"Enter at most {decimals} decimal places")
    if fraction and not _PLAIN_INTEGER.fullmatch(fraction):
        raise ValueError("Enter a valid amount")
    major = int(integer_text.replace(",", ""))
    minor = int(fraction.ljust(decimals, "0")) if decimals else 0
    value: int = major * (10**decimals) + minor
    if negative:
        value = -value
    if abs(value) > MAX_MINOR_UNITS:
        raise ValueError("Amount is too large")
    return value


def format_amount(value: int, decimals: int) -> str:
    """Format minor units without changing their value."""
    if decimals not in (0, 2, 3):
        raise ValueError("Unsupported decimal places")
    sign = "-" if value < 0 else ""
    major, minor = divmod(abs(value), 10**decimals)
    whole = f"{major:,}"
    if decimals == 0:
        return sign + whole
    return f"{sign}{whole}.{minor:0{decimals}d}"


def display_name(name: str) -> str:
    cleaned = " ".join(unicodedata.normalize("NFKC", name).split())
    if not cleaned:
        raise ValueError("Enter a name")
    return cleaned


def name_key(name: str) -> str:
    return display_name(name).casefold()


def valid_date(value: str) -> date:
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("Date must be YYYY-MM-DD")
    return parsed
