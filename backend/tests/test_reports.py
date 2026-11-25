import uuid
from datetime import date
from decimal import Decimal

from app.services.reports import (
    CreditRow,
    Inputs,
    InvoiceRow,
    LineRow,
    PaymentRow,
    QuoteRow,
    compute_metrics,
    month_bounds,
    shift_period,
)

D = Decimal
A, B = uuid.uuid4(), uuid.uuid4()


def inv(cust: uuid.UUID, issued: date, due: date, subtotal: str) -> InvoiceRow:
    s = D(subtotal)
    return InvoiceRow(uuid.uuid4(), cust, issued, due, s, (s * D("1.15")).quantize(D("0.01")))


def test_period_helpers() -> None:
    assert month_bounds("2026-02") == (date(2026, 2, 1), date(2026, 2, 28))
    assert month_bounds("2026-12") == (date(2026, 12, 1), date(2026, 12, 31))
    assert shift_period("2026-01", -1) == "2025-12"
    assert shift_period("2026-11", -12) == "2025-11"
    assert shift_period("2026-12", 1) == "2027-01"


def build() -> Inputs:
    i1 = inv(A, date(2026, 10, 3), date(2026, 11, 2), "1000.00")  # 1150 incl
    i2 = inv(B, date(2026, 10, 20), date(2026, 10, 30), "400.00")  # 460 incl
    i_sep = inv(A, date(2026, 9, 5), date(2026, 9, 30), "800.00")  # 920 incl
    i_last_year = inv(A, date(2025, 10, 10), date(2025, 11, 9), "500.00")
    return Inputs(
        invoices=[i1, i2, i_sep, i_last_year],
        payments=[
            PaymentRow(i_sep.id, date(2026, 10, 1), D("920.00")),  # old debt paid in Oct
            PaymentRow(i1.id, date(2026, 10, 25), D("500.00")),
            PaymentRow(i1.id, date(2026, 11, 5), D("650.00")),  # after the period
            PaymentRow(i_last_year.id, date(2025, 10, 20), D("575.00")),
        ],
        credits=[CreditRow(i2.id, B, date(2026, 10, 28), D("100.00"), D("115.00"))],
        lines=[
            LineRow(i1.id, None, "Geyser install\n150L", D("900.00")),
            LineRow(i1.id, None, "Copper pipe", D("100.00")),
            LineRow(i2.id, None, "Geyser install", D("400.00")),
            LineRow(i_sep.id, None, "Not in October", D("800.00")),
        ],
        quotes=[
            QuoteRow(date(2026, 10, 1), date(2026, 10, 4), True),
            QuoteRow(date(2026, 10, 10), None, False),
            QuoteRow(date(2026, 10, 15), date(2026, 10, 25), True),
            QuoteRow(date(2026, 9, 20), date(2026, 10, 2), True),  # sent in Sept, accepted Oct
        ],
        customer_created={A: date(2025, 1, 1), B: date(2026, 10, 2)},
        customer_names={A: "Khumalo Construction", B: "Cape Fresh Foods"},
    )


def test_october_metrics() -> None:
    m = compute_metrics(build(), "2026-10")
    assert m["revenue"] == "1300.00"  # 1000 + 400 - 100 credit, excl. VAT
    assert m["invoiced"] == "1495.00"  # 1150 + 460 - 115
    assert m["collected"] == "1420.00"  # 920 + 500
    assert m["collection_rate"] == 0.9498  # 1420 / 1495
    # At 31 Oct: i1 owes 650 (due 2 Nov: current), i2 owes 460-115=345 (due 30 Oct: 1 day late)
    assert (m["outstanding"], m["overdue"]) == ("995.00", "345.00")
    assert m["ageing"]["current"] == "650.00" and m["ageing"]["d30"] == "345.00"
    # DSO: 995 / invoiced in the 90 days to 31 Oct (920 + 1150 + 460 - 115 = 2415) x 90
    assert m["dso_days"] == 37
    assert (m["invoice_count"], m["average_invoice"]) == (2, "747.50")
    assert m["quotes_sent"] == 3
    assert m["quote_conversion"] == 0.6667
    assert m["avg_days_to_accept"] == 8.3  # (3 + 10 + 12) / 3: quotes accepted in October
    assert (m["active_customers"], m["new_customers"]) == (2, 1)
    assert [c["name"] for c in m["top_customers"]] == ["Khumalo Construction", "Cape Fresh Foods"]
    assert m["top_customers"][1]["revenue"] == "300.00"  # net of the credit
    # Products grouped by name (no product id): Geyser install = 900 + 400
    assert m["top_products"][0] == {"name": "Geyser install", "revenue": "1300.00", "share": 1.0}
    assert m["change"]["revenue_mom"] == 0.625  # 1300 vs 800
    assert m["change"]["revenue_yoy"] == 1.6  # 1300 vs 500
    assert m["change"]["collected_yoy"] == 1.4696  # 1420 vs 575
    assert len(m["trend"]) == 12 and m["trend"][-1]["period"] == "2026-10"
    assert m["trend"][-2] == {
        "period": "2026-09",
        "revenue": "800.00",
        "invoiced": "920.00",
        "collected": "0.00",
    }
    assert m["partial"] is False


def test_balances_rewind_to_period_end() -> None:
    # In September, i_sep (920) was still unpaid and overdue on 30 Sep? Due 30 Sep -> current.
    m = compute_metrics(build(), "2026-09")
    assert m["outstanding"] == "920.00"
    assert m["overdue"] == "0.00"
    assert m["change"]["revenue_mom"] is None  # nothing in August to compare with


def test_month_to_date_compares_like_for_like() -> None:
    m = compute_metrics(build(), "2026-10", as_of=date(2026, 10, 10))
    assert m["partial"] is True
    assert m["end"] == "2026-10-10"
    assert m["revenue"] == "1000.00"  # only i1 so far
    # September's first 10 days: i_sep (800) -> +25%
    assert m["change"]["revenue_mom"] == 0.25


def test_empty_business() -> None:
    m = compute_metrics(Inputs(), "2026-10")
    assert (m["revenue"], m["collection_rate"], m["dso_days"], m["average_invoice"]) == (
        "0.00",
        None,
        None,
        None,
    )
    assert m["top_customers"] == [] and m["quote_conversion"] is None
