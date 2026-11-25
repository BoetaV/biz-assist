from datetime import date
from decimal import Decimal

from app.services.debtors import Entry, age_balances, bucket_for, build_statement

D = Decimal
AS_OF = date(2026, 11, 24)


def test_bucket_boundaries() -> None:
    assert bucket_for(date(2026, 12, 1), AS_OF) == "current"  # not due yet
    assert bucket_for(AS_OF, AS_OF) == "current"  # due today is not overdue
    assert bucket_for(date(2026, 11, 23), AS_OF) == "d30"  # 1 day late
    assert bucket_for(date(2026, 10, 25), AS_OF) == "d30"  # 30 days
    assert bucket_for(date(2026, 10, 24), AS_OF) == "d60"  # 31 days
    assert bucket_for(date(2026, 9, 25), AS_OF) == "d60"  # 60
    assert bucket_for(date(2026, 9, 24), AS_OF) == "d90"  # 61
    assert bucket_for(date(2026, 8, 26), AS_OF) == "d90"  # 90
    assert bucket_for(date(2026, 8, 25), AS_OF) == "d120"  # 91
    assert bucket_for(date(2025, 1, 1), AS_OF) == "d120"


def test_age_balances() -> None:
    a = age_balances(
        [
            (date(2026, 12, 10), D("1000.00")),
            (date(2026, 11, 1), D("250.50")),
            (date(2026, 11, 20), D("100.00")),
            (date(2026, 7, 1), D("75.25")),
            (date(2026, 7, 1), D("0.00")),
        ],
        AS_OF,
    )
    assert (a.current, a.d30, a.d60, a.d90, a.d120) == (
        D("1000.00"),
        D("350.50"),
        D("0"),
        D("0"),
        D("75.25"),
    )
    assert a.total == D("1425.75")
    assert a.overdue == D("425.75")


def test_statement_running_balance_and_opening() -> None:
    entries = [
        Entry(date(2026, 8, 1), "invoice", "INV-1", "old", D("500.00")),
        Entry(date(2026, 8, 15), "payment", "EFT1", "pay", D("-200.00")),
        Entry(date(2026, 10, 3), "invoice", "INV-2", "Invoice", D("1000.00")),
        # Same day: invoice before its credit note before its payment.
        Entry(date(2026, 10, 10), "payment", "EFT2", "pay", D("-400.00")),
        Entry(date(2026, 10, 10), "credit_note", "CN-1", "credit", D("-100.00")),
        Entry(date(2026, 10, 10), "invoice", "INV-3", "Invoice", D("50.00")),
        Entry(date(2026, 12, 1), "invoice", "INV-4", "after the period", D("999.00")),
    ]
    st = build_statement(entries, date(2026, 10, 1), date(2026, 10, 31))
    assert st.opening_balance == D("300.00")
    assert [(ln.reference, ln.debit, ln.credit, ln.balance) for ln in st.lines] == [
        ("INV-2", D("1000.00"), D("0"), D("1300.00")),
        ("INV-3", D("50.00"), D("0"), D("1350.00")),
        ("CN-1", D("0"), D("100.00"), D("1250.00")),
        ("EFT2", D("0"), D("400.00"), D("850.00")),
    ]
    assert st.closing_balance == D("850.00")


def test_empty_statement() -> None:
    st = build_statement([], date(2026, 10, 1), date(2026, 10, 31))
    assert (st.opening_balance, st.closing_balance, st.lines) == (D("0"), D("0"), [])
