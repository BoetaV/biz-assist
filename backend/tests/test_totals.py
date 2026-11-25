from decimal import Decimal

from app.services.totals import LineInput, calculate, line_net, vat_rate_for

D = Decimal


def L(qty: str, price: str, disc: str = "0", vat: str = "15") -> LineInput:  # noqa: N802
    return LineInput(qty=D(qty), unit_price=D(price), discount_pct=D(disc), vat_rate=D(vat))


def test_single_line_with_vat() -> None:
    t = calculate([L("1", "4500.00")])
    assert t.subtotal == D("4500.00")
    assert t.vat_total == D("675.00")
    assert t.total == D("5175.00")


def test_fractional_qty_and_discount() -> None:
    # 2.5 h x R 480 = 1200, less 10% = 1080
    assert line_net(L("2.5", "480.00", "10")) == D("1080.00")
    # 3 x 33.33 = 99.99, less 12.5% = 87.49125 -> 87.49
    assert line_net(L("3", "33.33", "12.5")) == D("87.49")


def test_rounding_half_up() -> None:
    # 1 x 0.005 rounds up to 0.01, never banker's rounding to 0.00
    assert line_net(L("1", "0.005")) == D("0.01")
    assert line_net(L("0.333", "10.00")) == D("3.33")


def test_vat_on_subtotal_per_rate_avoids_cent_drift() -> None:
    # Three lines of R 0.10: per-line VAT would be 3 x round(0.015) = 3 x 0.02 = 0.06.
    # VAT on the rate subtotal: round(0.30 x 15%) = round(0.045) = 0.05.
    t = calculate([L("1", "0.10")] * 3)
    assert t.subtotal == D("0.30")
    assert t.vat_total == D("0.05")
    assert t.total == D("0.35")


def test_mixed_rates_breakdown() -> None:
    t = calculate([L("2", "100.00"), L("1", "50.00", vat="0"), L("1", "99.99")])
    assert t.line_totals == [D("200.00"), D("50.00"), D("99.99")]
    assert t.subtotal == D("349.99")
    assert [(b.rate, b.net, b.vat) for b in t.vat_breakdown] == [
        (D("15"), D("299.99"), D("45.00")),  # 44.9985 -> 45.00
        (D("0"), D("50.00"), D("0.00")),
    ]
    assert t.vat_total == D("45.00")
    assert t.total == D("394.99")


def test_empty_document() -> None:
    t = calculate([])
    assert (t.subtotal, t.vat_total, t.total) == (D("0.00"), D("0.00"), D("0.00"))
    assert t.vat_breakdown == []


def test_full_discount_and_zero_price() -> None:
    t = calculate([L("5", "200.00", "100"), L("1", "0")])
    assert t.total == D("0.00")


def test_vat_rate_rules() -> None:
    assert vat_rate_for(business_vat_registered=True, line_vat_applicable=True) == D("15.00")
    assert vat_rate_for(business_vat_registered=True, line_vat_applicable=False) == D("0")
    assert vat_rate_for(business_vat_registered=False, line_vat_applicable=True) == D("0")
