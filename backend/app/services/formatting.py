"""Display formatting for PDFs and messages. Matches frontend/lib/format.ts."""

from datetime import date
from decimal import Decimal

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_NBSP = chr(0xA0)


def format_zar(value: Decimal | int | str) -> str:
    """`R 12 345,67` (no-break spaces so amounts never wrap)."""
    d = Decimal(value).quantize(Decimal("0.01"))
    sign = "-" if d < 0 else ""
    whole, cents = f"{abs(d):,.2f}".split(".")
    return f"{sign}R{_NBSP}{whole.replace(',', _NBSP)},{cents}"


def format_date(d: date) -> str:
    """`24 Nov 2026`, independent of the server's locale."""
    return f"{d.day} {_MONTHS[d.month - 1]} {d.year}"


def format_qty(d: Decimal) -> str:
    """2.500 -> `2,5`; 3.000 -> `3`."""
    return f"{d.normalize():f}".replace(".", ",")


def format_pct(d: Decimal) -> str:
    return f"{format_qty(d)}%"
