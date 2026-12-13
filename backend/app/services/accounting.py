"""For the accountant (milestone 12): output VAT per period, and CSV exports.

VAT is on the invoice basis: an invoice counts in the period of its issue date (the tax point
for most small suppliers), credit notes reduce output tax in the period they're issued. Void
and draft invoices are left out. Biz-Assist doesn't record purchases, so input tax isn't here.
"""

import csv
import io
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    Business,
    CreditNote,
    Customer,
    DocumentLine,
    Invoice,
    InvoiceStatus,
    Payment,
    Refund,
    RefundStatus,
)
from app.schemas.document import VatLine
from app.services.documents import invoice_query_for, vat_breakdown

ZERO = Decimal("0.00")
ExportKind = Literal["invoices", "invoice-lines", "credit-notes", "payments", "customers"]
EXPORT_KINDS: tuple[ExportKind, ...] = (
    "invoices",
    "invoice-lines",
    "credit-notes",
    "payments",
    "customers",
)


@dataclass
class RateTotal:
    rate: Decimal
    net: Decimal
    vat: Decimal

    @property
    def gross(self) -> Decimal:
        return self.net + self.vat


@dataclass
class VatSummary:
    start: date
    end: date
    vat_registered: bool
    supplies: list[RateTotal]
    credits: list[RateTotal]
    invoice_count: int
    credit_note_count: int

    def _sum(self, rows: list[RateTotal], *, zero: bool | None = None) -> tuple[Decimal, Decimal]:
        picked = [r for r in rows if zero is None or (r.rate == 0) == zero]
        return sum((r.net for r in picked), ZERO), sum((r.vat for r in picked), ZERO)

    @property
    def standard_net(self) -> Decimal:
        return self._sum(self.supplies, zero=False)[0] - self._sum(self.credits, zero=False)[0]

    @property
    def zero_rated_net(self) -> Decimal:
        return self._sum(self.supplies, zero=True)[0] - self._sum(self.credits, zero=True)[0]

    @property
    def output_vat(self) -> Decimal:
        return self._sum(self.supplies)[1] - self._sum(self.credits)[1]


def add_up(breakdowns: Iterable[Sequence[VatLine]]) -> list[RateTotal]:
    by_rate: dict[Decimal, RateTotal] = {}
    for lines in breakdowns:
        for b in lines:
            row = by_rate.setdefault(b.rate, RateTotal(b.rate, ZERO, ZERO))
            row.net += b.net
            row.vat += b.vat
    return sorted(by_rate.values(), key=lambda r: r.rate, reverse=True)


async def _invoices(
    session: AsyncSession, business_id: uuid.UUID, start: date, end: date
) -> list[Invoice]:
    return list(
        (
            await session.execute(
                invoice_query_for(business_id)
                .where(
                    Invoice.status.not_in([InvoiceStatus.draft, InvoiceStatus.void]),
                    Invoice.issue_date >= start,
                    Invoice.issue_date <= end,
                )
                .order_by(Invoice.issue_date, Invoice.number)
            )
        ).scalars()
    )


async def _credit_notes(
    session: AsyncSession, business_id: uuid.UUID, start: date, end: date
) -> list[CreditNote]:
    return list(
        (
            await session.execute(
                select(CreditNote)
                .where(
                    CreditNote.business_id == business_id,
                    CreditNote.issue_date >= start,
                    CreditNote.issue_date <= end,
                )
                .options(
                    selectinload(CreditNote.lines),
                    selectinload(CreditNote.customer),
                    selectinload(CreditNote.invoice),
                )
                .order_by(CreditNote.issue_date, CreditNote.number)
            )
        ).scalars()
    )


async def vat_summary(
    session: AsyncSession, business: Business, start: date, end: date
) -> VatSummary:
    invoices = await _invoices(session, business.id, start, end)
    notes = await _credit_notes(session, business.id, start, end)
    return VatSummary(
        start=start,
        end=end,
        vat_registered=business.vat_registered,
        supplies=add_up(vat_breakdown(i.lines) for i in invoices),
        credits=add_up(vat_breakdown(n.lines) for n in notes),
        invoice_count=len(invoices),
        credit_note_count=len(notes),
    )


# --- CSV exports ----------------------------------------------------------------------


def safe(value: object) -> str:
    """CSV cell. Text that a spreadsheet would run as a formula is defused with a quote."""
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).replace("\r\n", " ").replace("\n", " ")
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _csv(header: list[str], rows: Iterable[Iterable[object]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    for row in rows:
        w.writerow([safe(v) for v in row])
    return "﻿" + buf.getvalue()  # BOM: Excel then reads UTF-8 (é, ñ...) correctly


def _plain(d: Decimal) -> str:
    """2.500 -> 2.5, 15.00 -> 15, 100 -> 100."""
    return f"{d.normalize():f}"


def _line_rows(lines: Sequence[DocumentLine]) -> list[DocumentLine]:
    return sorted(lines, key=lambda line: line.position)


async def export(
    session: AsyncSession, business_id: uuid.UUID, kind: ExportKind, start: date, end: date
) -> str:
    if kind == "invoices":
        invoices = await _invoices(session, business_id, start, end)
        return _csv(
            [
                "Number", "Issue date", "Due date", "Status", "Customer", "Customer VAT no",
                "Excl VAT", "VAT", "Total", "Paid", "Credited", "Balance",
            ],
            (
                [
                    i.number, i.issue_date, i.due_date, i.status.value, i.customer.name,
                    i.customer.vat_no, i.subtotal, i.vat_total, i.total, i.amount_paid,
                    i.amount_credited, i.balance,
                ]
                for i in invoices
            ),
        )  # fmt: skip
    if kind == "invoice-lines":
        invoices = await _invoices(session, business_id, start, end)
        return _csv(
            [
                "Invoice", "Issue date", "Customer", "Description", "Qty", "Unit price",
                "Discount %", "VAT rate %", "Line total excl VAT",
            ],
            (
                [
                    i.number, i.issue_date, i.customer.name, line.description, _plain(line.qty),
                    line.unit_price, line.discount_pct, _plain(line.vat_rate), line.line_total,
                ]
                for i in invoices
                for line in _line_rows(i.lines)
            ),
        )  # fmt: skip
    if kind == "credit-notes":
        notes = await _credit_notes(session, business_id, start, end)
        return _csv(
            ["Number", "Issue date", "Invoice", "Customer", "Reason", "Excl VAT", "VAT", "Total"],
            (
                [
                    n.number, n.issue_date, n.invoice.number, n.customer.name, n.reason,
                    n.subtotal, n.vat_total, n.total,
                ]
                for n in notes
            ),
        )  # fmt: skip
    if kind == "payments":
        rows = (
            await session.execute(
                select(Payment, Invoice.number, Customer.name)
                .join(Invoice, Invoice.id == Payment.invoice_id)
                .join(Customer, Customer.id == Payment.customer_id)
                .where(
                    Payment.business_id == business_id,
                    Payment.paid_at >= start,
                    Payment.paid_at <= end,
                )
                .order_by(Payment.paid_at)
            )
        ).all()
        back = (
            await session.execute(
                select(Refund, Invoice.number, Customer.name)
                .join(Invoice, Invoice.id == Refund.invoice_id)
                .join(Customer, Customer.id == Refund.customer_id)
                .where(
                    Refund.business_id == business_id,
                    Refund.status == RefundStatus.succeeded,
                    Refund.effective_on >= start,
                    Refund.effective_on <= end,
                )
            )
        ).all()
        table: list[tuple[date, list[object]]] = [
            (p.paid_at, [p.paid_at, num, name, p.amount, p.method.value, p.reference])
            for p, num, name in rows
        ]
        table += [
            (r.effective_on, [r.effective_on, num, name, -r.amount, r.kind.value, r.reason])
            for r, num, name in back
            if r.effective_on
        ]
        return _csv(
            ["Date", "Invoice", "Customer", "Amount", "Method", "Reference"],
            (row for _, row in sorted(table, key=lambda item: item[0])),
        )
    customers = (
        await session.execute(
            select(Customer).where(Customer.business_id == business_id).order_by(Customer.name)
        )
    ).scalars()
    return _csv(
        ["Name", "Contact person", "Email", "Phone", "VAT no", "Address"],
        (
            [c.name, c.contact_person, c.email, c.phone_whatsapp, c.vat_no, c.address]
            for c in customers
        ),
    )
