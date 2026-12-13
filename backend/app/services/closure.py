"""Three-way matching (milestone 14). Pure functions: invoice <-> delivery <-> payment.

An order is closed only when the invoice is settled and everything on its delivery notes was
delivered or credited. Lines that were never put on a delivery note (labour, call-out fees)
don't need delivering.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

ZERO = Decimal("0")
DeliveryState = Literal["none", "pending", "check", "disputed", "short", "complete"]
OrderState = Literal["not_tracked", "open", "needs_attention", "closed"]


@dataclass(frozen=True, slots=True)
class OrderLine:
    id: uuid.UUID
    qty: Decimal


@dataclass(frozen=True, slots=True)
class NoteLine:
    line_id: uuid.UUID
    delivered: Decimal | None
    credited: Decimal = ZERO


@dataclass(frozen=True, slots=True)
class Note:
    status: str
    needs_check: bool
    lines: Sequence[NoteLine]


@dataclass
class Closure:
    state: OrderState
    delivery: DeliveryState
    settled: bool
    # Still missing once every note is finished: invoice line id -> quantity.
    shortfall: dict[uuid.UUID, Decimal] = field(default_factory=dict)


def evaluate(lines: Sequence[OrderLine], notes: Sequence[Note], *, settled: bool) -> Closure:
    """`settled`: nothing more is owed (paid, or credited in full)."""
    live = [n for n in notes if n.status != "cancelled"]
    if not live:
        return Closure("not_tracked", "none", settled)
    got: dict[uuid.UUID, Decimal] = {}
    for n in live:
        for ln in n.lines:
            got[ln.line_id] = got.get(ln.line_id, ZERO) + (ln.delivered or ZERO) + ln.credited
    missing = {ln.id: ln.qty - got[ln.id] for ln in lines if ln.id in got and ln.qty > got[ln.id]}

    delivery: DeliveryState
    if any(n.status == "disputed" for n in live):
        delivery = "disputed"
    elif any(n.needs_check for n in live):
        delivery = "check"
    elif any(n.status in ("issued", "out_for_delivery") for n in live):
        delivery = "pending"
    elif missing:
        delivery = "short"
    else:
        delivery = "complete"

    state: OrderState = "open"
    if delivery in ("disputed", "check", "short"):
        state = "needs_attention"
    elif delivery == "complete" and settled:
        state = "closed"
    return Closure(state, delivery, settled, missing if delivery == "short" else {})
