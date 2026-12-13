"""Debtors: age analysis and statements of account.

The maths lives in pure functions (`age_balances`, `build_statement`) that are unit-tested;
the async functions around them only load rows.

Ageing buckets are counted from the invoice's due date (CLAUDE.md §5):
  current = not yet due, d30 = 1-30 days overdue, d60 = 31-60, d90 = 61-90, d120 = over 90.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import BusinessContext
from app.models import (
    CreditNote,
    Customer,
    Invoice,
    InvoiceStatus,
    Payment,
    Refund,
    RefundKind,
    RefundStatus,
)
from app.services.formatting import format_date
from app.services.totals import ZERO

Bucket = Literal["current", "d30", "d60", "d90", "d120"]
BUCKETS: tuple[Bucket, ...] = ("current", "d30", "d60", "d90", "d120")
_OPEN = (InvoiceStatus.sent, InvoiceStatus.partially_paid)


def bucket_for(due: date, as_of: date) -> Bucket:
    days = (as_of - due).days
    if days <= 0:
        return "current"
    if days <= 30:
        return "d30"
    if days <= 60:
        return "d60"
    if days <= 90:
        return "d90"
    return "d120"


@dataclass
class Ageing:
    current: Decimal = ZERO
    d30: Decimal = ZERO
    d60: Decimal = ZERO
    d90: Decimal = ZERO
    d120: Decimal = ZERO

    @property
    def total(self) -> Decimal:
        return self.current + self.d30 + self.d60 + self.d90 + self.d120

    @property
    def overdue(self) -> Decimal:
        return self.total - self.current

    def add(self, bucket: Bucket, amount: Decimal) -> None:
        setattr(self, bucket, getattr(self, bucket) + amount)


def age_balances(items: Iterable[tuple[date, Decimal]], as_of: date) -> Ageing:
    """Age (due_date, outstanding balance) pairs as at `as_of`."""
    ageing = Ageing()
    for due, balance in items:
        if balance:
            ageing.add(bucket_for(due, as_of), balance)
    return ageing


# --- statement ------------------------------------------------------------------------

EntryKind = Literal["invoice", "payment", "credit_note", "refund"]
# Same-day ordering: the invoice first, then what reduced it.
_ORDER: dict[EntryKind, int] = {"invoice": 0, "credit_note": 1, "payment": 2, "refund": 3}


@dataclass(frozen=True)
class Entry:
    date: date
    kind: EntryKind
    reference: str
    description: str
    amount: Decimal  # + increases what the customer owes (invoice), - reduces it


@dataclass
class StatementLine:
    date: date
    kind: EntryKind
    reference: str
    description: str
    debit: Decimal
    credit: Decimal
    balance: Decimal


@dataclass
class Statement:
    start: date
    end: date
    opening_balance: Decimal
    lines: list[StatementLine] = field(default_factory=list)
    closing_balance: Decimal = ZERO
    ageing: Ageing = field(default_factory=Ageing)


def build_statement(entries: Iterable[Entry], start: date, end: date) -> Statement:
    """Opening balance (everything before `start`), the period's lines with a running
    balance, and the closing balance at `end`. Entries after `end` are ignored."""
    ordered = sorted(entries, key=lambda e: (e.date, _ORDER[e.kind], e.reference))
    opening = sum((e.amount for e in ordered if e.date < start), ZERO)
    st = Statement(start=start, end=end, opening_balance=opening)
    running = opening
    for e in ordered:
        if start <= e.date <= end:
            running += e.amount
            st.lines.append(
                StatementLine(
                    date=e.date,
                    kind=e.kind,
                    reference=e.reference,
                    description=e.description,
                    debit=e.amount if e.amount > 0 else ZERO,
                    credit=-e.amount if e.amount < 0 else ZERO,
                    balance=running,
                )
            )
    st.closing_balance = running
    return st


_METHOD = {
    "eft": "EFT",
    "cash": "Cash",
    "card": "Card",
    "payment_link": "Payment link",
    "other": "Payment",
}


async def customer_statement(
    session: AsyncSession, ctx: BusinessContext, customer: Customer, start: date, end: date
) -> Statement:
    """Every issued (non-void) invoice, payment and credit note for the customer."""
    return await statement_for(session, ctx.business_id, customer, start, end)


async def statement_for(
    session: AsyncSession, business_id: uuid.UUID, customer: Customer, start: date, end: date
) -> Statement:
    """`customer_statement` for callers without a signed-in user (worker, share links)."""
    biz, cid = business_id, customer.id
    issued = and_(
        Invoice.business_id == biz,
        Invoice.customer_id == cid,
        Invoice.status.not_in((InvoiceStatus.draft, InvoiceStatus.void)),
        Invoice.issue_date <= end,
    )
    invoices = list((await session.execute(select(Invoice).where(issued))).scalars())
    payments = (
        await session.execute(
            select(Payment, Invoice.number)
            .join(Invoice, Invoice.id == Payment.invoice_id)
            .where(Payment.business_id == biz, Payment.customer_id == cid, Payment.paid_at <= end)
        )
    ).all()
    credits = (
        await session.execute(
            select(CreditNote, Invoice.number)
            .join(Invoice, Invoice.id == CreditNote.invoice_id)
            .where(
                CreditNote.business_id == biz,
                CreditNote.customer_id == cid,
                CreditNote.issue_date <= end,
            )
        )
    ).all()

    entries = [
        Entry(
            i.issue_date,
            "invoice",
            i.number or "",
            f"Invoice, due {format_date(i.due_date)}",
            i.total,
        )
        for i in invoices
    ]
    entries += [
        Entry(
            p.paid_at,
            "payment",
            p.reference or inv_no or "",
            f"{_METHOD[p.method.value]} received for {inv_no}",
            -p.amount,
        )
        for p, inv_no in payments
    ]
    entries += [
        Entry(
            c.issue_date, "credit_note", c.number, f"Credit note on {inv_no}: {c.reason}", -c.total
        )
        for c, inv_no in credits
    ]
    returned = (
        await session.execute(
            select(Refund, Invoice.number)
            .join(Invoice, Invoice.id == Refund.invoice_id)
            .where(
                Refund.business_id == biz,
                Refund.customer_id == cid,
                Refund.status == RefundStatus.succeeded,
                Refund.effective_on <= end,
            )
        )
    ).all()
    entries += [
        Entry(
            r.effective_on or r.created_at.date(),
            "refund",
            inv_no or "",
            f"Refund to you on {inv_no}"
            if r.kind is RefundKind.refund
            else f"Payment reversed on {inv_no}",
            r.amount,
        )
        for r, inv_no in returned
    ]
    st = build_statement(entries, start, end)
    # Ageing as at the statement date: what's still owed on each open invoice.
    st.ageing = age_balances(((i.due_date, i.balance) for i in invoices if i.status in _OPEN), end)
    return st


@dataclass
class CustomerAgeing:
    customer_id: uuid.UUID
    name: str
    phone_whatsapp: str | None
    whatsapp_opt_in: bool
    email: str | None
    ageing: Ageing
    invoices: int
    oldest_due: date


async def ageing_report(
    session: AsyncSession, ctx: BusinessContext, as_of: date
) -> tuple[Ageing, list[CustomerAgeing]]:
    """Business-wide age analysis plus one row per customer who owes something."""
    rows = (
        await session.execute(
            select(Invoice.customer_id, Invoice.due_date, Invoice.balance, Customer)
            .join(Customer, Customer.id == Invoice.customer_id)
            .where(
                Invoice.business_id == ctx.business_id,
                Invoice.status.in_(_OPEN),
                Invoice.balance > 0,
            )
        )
    ).all()
    per_customer: dict[uuid.UUID, list[tuple[date, Decimal]]] = defaultdict(list)
    customers: dict[uuid.UUID, Customer] = {}
    for cid, due, balance, cust in rows:
        per_customer[cid].append((due, balance))
        customers[cid] = cust

    report = [
        CustomerAgeing(
            customer_id=cid,
            name=customers[cid].name,
            phone_whatsapp=customers[cid].phone_whatsapp,
            whatsapp_opt_in=customers[cid].whatsapp_opt_in,
            email=customers[cid].email,
            ageing=age_balances(items, as_of),
            invoices=len(items),
            oldest_due=min(d for d, _ in items),
        )
        for cid, items in per_customer.items()
    ]
    # Most overdue money first: that's who to phone.
    report.sort(key=lambda r: (-r.ageing.overdue, -r.ageing.total, r.name.lower()))
    total = age_balances(((d, b) for items in per_customer.values() for d, b in items), as_of)
    return total, report


def default_period(today: date) -> tuple[date, date]:
    """Statement default: the last 3 months up to today."""
    return (today.replace(day=1) - timedelta(days=62)).replace(day=1), today
