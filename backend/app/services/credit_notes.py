"""Credit notes: the SARS-compliant way to reduce what's owed on an issued invoice.

A credit note is issued immediately with its own gap-free number (CN-000001) and is never
edited or deleted. Its total can't exceed what's still owed on the invoice; money already
received goes back through a refund (services/refunds.py).
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.deps import BusinessContext
from app.models import CreditNote, Customer, DocumentKind, Invoice, InvoiceStatus
from app.schemas.common import Page
from app.schemas.document import CreditNoteIn, CreditNoteListItem, CreditNoteOut, VatLine
from app.services import documents as docs
from app.services.formatting import format_zar
from app.services.numbering import next_number
from app.services.totals import ZERO

_CREDITABLE = (InvoiceStatus.sent, InvoiceStatus.partially_paid)


def credit_note_out(cn: CreditNote) -> CreditNoteOut:
    return CreditNoteOut.model_validate(
        {
            "id": cn.id,
            "number": cn.number,
            "invoice_id": cn.invoice_id,
            "invoice_number": cn.invoice.number or "",
            "customer": cn.customer,
            "issue_date": cn.issue_date,
            "reason": cn.reason,
            "subtotal": cn.subtotal,
            "vat_total": cn.vat_total,
            "total": cn.total,
            "lines": cn.lines,
            "vat_breakdown": [
                VatLine(rate=b.rate, net=b.net, vat=b.vat)
                for b in docs._totals_of(cn.lines).vat_breakdown
                if b.rate > 0
            ],
            "created_at": cn.created_at,
        }
    )


async def get_credit_note(
    session: AsyncSession, ctx: BusinessContext, credit_note_id: uuid.UUID, *, fresh: bool = False
) -> CreditNote:
    stmt = (
        select(CreditNote)
        .where(CreditNote.business_id == ctx.business_id, CreditNote.id == credit_note_id)
        .options(
            selectinload(CreditNote.lines),
            selectinload(CreditNote.customer),
            selectinload(CreditNote.invoice),
        )
    )
    if fresh:
        stmt = stmt.execution_options(populate_existing=True)
    cn = (await session.execute(stmt)).scalar_one_or_none()
    if cn is None:
        raise docs.NotFoundError
    return cn


async def issue_credit_note(
    session: AsyncSession, ctx: BusinessContext, invoice_id: uuid.UUID, data: CreditNoteIn
) -> CreditNote:
    invoice = await docs.get_invoice(session, ctx, invoice_id, lock=True)
    cn = await add_credit_note(session, ctx, invoice, data)
    await session.commit()
    return await get_credit_note(session, ctx, cn.id, fresh=True)


async def add_credit_note(
    session: AsyncSession, ctx: BusinessContext, invoice: Invoice, data: CreditNoteIn
) -> CreditNote:
    """Number and add a credit note on a locked invoice. The caller commits."""
    if invoice.status not in _CREDITABLE:
        raise docs.DocumentError(
            "Only sent invoices with an amount still owing can be credited."
            if invoice.status is not InvoiceStatus.draft
            else "Drafts can simply be edited or deleted."
        )
    await docs._check_refs(session, ctx, invoice.customer_id, data.lines)
    lines, totals = docs._build_lines(ctx, data.lines)
    if totals.total <= ZERO:
        raise docs.DocumentError("The credit note total must be more than R0.", 422)
    if totals.total > invoice.balance:
        raise docs.DocumentError(
            f"That's more than the {format_zar(invoice.balance)} still owed on "
            f"{invoice.number}. To give back money that was already paid, refund the payment.",
            422,
        )

    cn = CreditNote(
        business_id=ctx.business_id,
        customer_id=invoice.customer_id,
        invoice_id=invoice.id,
        number=await next_number(session, ctx.business, DocumentKind.credit_note),
        issue_date=docs.today_sa(),
        reason=data.reason,
        subtotal=totals.subtotal,
        vat_total=totals.vat_total,
        total=totals.total,
    )
    cn.lines = lines
    session.add(cn)
    invoice.amount_credited += totals.total
    docs.settle(invoice)
    await session.flush()
    docs._audit(
        session,
        ctx,
        "credit_note.issued",
        invoice,
        {"credit_note": cn.number, "total": str(cn.total)},
    )
    return cn


async def list_credit_notes(
    session: AsyncSession,
    ctx: BusinessContext,
    *,
    customer_id: uuid.UUID | None,
    limit: int,
    offset: int,
) -> Page[CreditNoteListItem]:
    stmt = (
        select(CreditNote, Customer.name, Invoice.number)
        .join(Customer, Customer.id == CreditNote.customer_id)
        .join(Invoice, Invoice.id == CreditNote.invoice_id)
        .where(CreditNote.business_id == ctx.business_id)
    )
    if customer_id:
        stmt = stmt.where(CreditNote.customer_id == customer_id)
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = await session.execute(
        stmt.order_by(CreditNote.issue_date.desc(), CreditNote.number.desc())
        .limit(limit)
        .offset(offset)
    )
    items = [
        CreditNoteListItem(
            id=cn.id,
            number=cn.number,
            invoice_id=cn.invoice_id,
            invoice_number=inv_no or "",
            customer_id=cn.customer_id,
            customer_name=name,
            issue_date=cn.issue_date,
            reason=cn.reason,
            total=cn.total,
        )
        for cn, name, inv_no in rows
    ]
    return Page[CreditNoteListItem](items=items, total=int(total), limit=limit, offset=offset)
