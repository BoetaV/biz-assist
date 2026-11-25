"""Suggest which open invoice a bank deposit pays (milestone 11). Pure functions.

Signals, strongest first:
- the invoice number in the payment reference ("INV-000123", "inv123", "INV 123"),
- the amount equals what's still owed (or the invoice total),
- the customer's name appears in the description.
A deposit larger than what's owed is never suggested: it can't be recorded against that invoice.
The owner always confirms; nothing is recorded automatically.
"""

import re
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

REF_SCORE = 60
BALANCE_SCORE = 30
TOTAL_SCORE = 15
NAME_SCORE = 20
MIN_SCORE = 30  # below this we don't suggest anything
HIGH_SCORE = 60  # "confirm all" only takes these

# Words that say nothing about who a customer is.
_GENERIC = {
    "PTY", "LTD", "CC", "INC", "THE", "AND", "TRADING", "SERVICES", "HOLDINGS", "GROUP",
    "COMPANY", "CO", "ENTERPRISES", "SA", "SOUTH", "AFRICA", "PROPRIETARY", "LIMITED", "NPC",
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class OpenInvoice:
    id: uuid.UUID
    number: str
    customer_name: str
    balance: Decimal
    total: Decimal


@dataclass(frozen=True, slots=True)
class Suggestion:
    invoice: OpenInvoice
    score: int
    confidence: Literal["high", "medium"]
    reasons: tuple[str, ...]


def _number_key(number: str) -> tuple[str, int] | None:
    m = re.fullmatch(r"([A-Z]*)\W*0*(\d+)", number.upper())
    return (m.group(1), int(m.group(2))) if m else None


def _reference_keys(description: str) -> set[tuple[str, int]]:
    """Every prefix+number in the text: 'INV-000123', 'inv123' and 'INV 123' all give
    ('INV', 123)."""
    text = description.upper()
    return {
        (prefix, int(digits))
        for prefix, digits in re.findall(r"\b([A-Z]{2,6})[\s\-/#:]*0*(\d{1,9})\b", text)
    }


def _name_tokens(name: str) -> set[str]:
    return {t for t in re.findall(r"[A-Z0-9]+", name.upper()) if len(t) >= 3 and t not in _GENERIC}


def score(description: str, amount: Decimal, inv: OpenInvoice) -> tuple[int, list[str]]:
    if amount <= 0 or amount > inv.balance:
        return 0, []
    points, reasons = 0, []
    key = _number_key(inv.number)
    if key is not None and key in _reference_keys(description):
        points += REF_SCORE
        reasons.append(f"reference {inv.number}")
    if amount == inv.balance:
        points += BALANCE_SCORE
        reasons.append("amount matches what's owed")
    elif amount == inv.total:
        points += TOTAL_SCORE
        reasons.append("amount matches the invoice total")
    words = set(re.findall(r"[A-Z0-9]+", description.upper()))
    if (tokens := _name_tokens(inv.customer_name)) and tokens & words:
        points += NAME_SCORE
        reasons.append(f"name {inv.customer_name}")
    return points, reasons


def suggest(description: str, amount: Decimal, invoices: list[OpenInvoice]) -> Suggestion | None:
    """The single best invoice, if it clearly beats every other."""
    scored = sorted(
        ((*score(description, amount, inv), inv) for inv in invoices),
        key=lambda t: t[0],
        reverse=True,
    )
    if not scored or scored[0][0] < MIN_SCORE:
        return None
    best, reasons, inv = scored[0]
    if len(scored) > 1 and scored[1][0] == best:
        return None  # a tie (e.g. two invoices for the same amount): let the owner choose
    return Suggestion(
        invoice=inv,
        score=best,
        confidence="high" if best >= HIGH_SCORE else "medium",
        reasons=tuple(reasons),
    )
