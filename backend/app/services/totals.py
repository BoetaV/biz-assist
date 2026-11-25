"""Document maths. Pure functions on Decimal: no floats, no database. Unit-tested.

Rules:
- line net = round(qty x unit_price x (1 - discount%), 2)        (excl. VAT)
- VAT is calculated once per rate on the sum of the nets at that rate, then rounded, rather
  than rounding each line's VAT and adding them up. This avoids cent drift on long invoices
  and is what SARS-compliant accounting packages do.
- total = subtotal + VAT
"""

from collections import defaultdict
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
SA_VAT_RATE = Decimal("15.00")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class LineInput:
    qty: Decimal
    unit_price: Decimal
    discount_pct: Decimal
    vat_rate: Decimal


@dataclass(frozen=True)
class VatBreakdown:
    rate: Decimal
    net: Decimal
    vat: Decimal


@dataclass(frozen=True)
class Totals:
    line_totals: list[Decimal]  # excl. VAT, per line, in input order
    subtotal: Decimal
    vat_total: Decimal
    total: Decimal
    vat_breakdown: list[VatBreakdown]  # one entry per rate, highest rate first


def line_net(line: LineInput) -> Decimal:
    gross = line.qty * line.unit_price
    discount = gross * line.discount_pct / Decimal(100)
    return money(gross - discount)


def calculate(lines: list[LineInput]) -> Totals:
    nets = [line_net(line) for line in lines]
    by_rate: dict[Decimal, Decimal] = defaultdict(lambda: ZERO)
    for line, net in zip(lines, nets, strict=True):
        by_rate[line.vat_rate] += net

    breakdown = [
        VatBreakdown(rate=rate, net=net, vat=money(net * rate / Decimal(100)))
        for rate, net in sorted(by_rate.items(), reverse=True)
    ]
    subtotal = money(sum(nets, ZERO))
    vat_total = money(sum((b.vat for b in breakdown), ZERO))
    return Totals(
        line_totals=nets,
        subtotal=subtotal,
        vat_total=vat_total,
        total=subtotal + vat_total,
        vat_breakdown=breakdown,
    )


def vat_rate_for(*, business_vat_registered: bool, line_vat_applicable: bool) -> Decimal:
    """VAT is only charged by VAT-registered businesses, and only on VATable items."""
    return SA_VAT_RATE if business_vat_registered and line_vat_applicable else ZERO
