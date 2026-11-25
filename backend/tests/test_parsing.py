from decimal import Decimal

import pytest

from app.services.parsing import normalize_phone, parse_bool, parse_money, split_tags

NBSP = chr(0xA0)  # Excel and Intl.NumberFormat insert these


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("082 123 4567", "+27821234567"),
        ("0821234567", "+27821234567"),
        ("082-123-4567", "+27821234567"),
        ("(082) 123 4567", "+27821234567"),
        ("+27 82 123 4567", "+27821234567"),
        ("0027821234567", "+27821234567"),
        ("27821234567", "+27821234567"),
        ("+254 712 345678", "+254712345678"),  # Kenya
        (f"082{NBSP}123{NBSP}4567", "+27821234567"),  # no-break spaces from Excel
    ],
)
def test_normalize_phone(raw: str, expected: str) -> None:
    assert normalize_phone(raw) == expected


@pytest.mark.parametrize("raw", ["12345", "082 123 456", "+27 82 123 45", "phone me", "+1"])
def test_normalize_phone_rejects(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_phone(raw)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1234.56", "1234.56"),
        ("R 1 234,56", "1234.56"),
        ("R1234", "1234.00"),
        ("1,234.56", "1234.56"),
        ("1.234,56", "1234.56"),
        ("1 234 567,8", "1234567.80"),
        ("1,234", "1234.00"),  # comma + 3 digits = thousands separator
        ("12,5", "12.50"),  # comma + 1-2 digits = decimal comma
        ("ZAR 99.999", "100.00"),  # rounds half up to cents
        (f"R{NBSP}450,00", "450.00"),
        ("0", "0.00"),
        (Decimal("10.005"), "10.01"),
        (12.1, "12.10"),
        (7, "7.00"),
    ],
)
def test_parse_money(raw: str, expected: str) -> None:
    assert parse_money(raw) == Decimal(expected)


@pytest.mark.parametrize("raw", ["", "abc", "R", "12a", "1.2.3,4,5"])
def test_parse_money_rejects(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_money(raw)


def test_parse_bool() -> None:
    assert parse_bool("Yes", default=False) is True
    assert parse_bool("n", default=True) is False
    assert parse_bool("", default=True) is True
    assert parse_bool("exempt", default=True) is False
    with pytest.raises(ValueError):
        parse_bool("maybe", default=True)


def test_split_tags() -> None:
    assert split_tags("VIP; Retail | wholesale,  ") == ["VIP", "Retail", "wholesale"]
