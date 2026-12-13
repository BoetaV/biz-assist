"""Quotes and invoices: drafting, issuing, lifecycle and payments.

Lifecycle
- Quote:   draft -> sent -> accepted | declined;  sent/accepted -> converted (makes a draft invoice)
           "expired" is derived: sent and valid_until has passed.
- Invoice: draft -> sent -> partially_paid -> paid;  sent (nothing paid) -> void
           "overdue" is derived: sent/partially_paid and due_date has passed.

Drafts are freely editable and deletable and have no number. Issuing ("mark as sent")
assigns the gap-free number; from then on the content is immutable.
"""

import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, Select, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.deps import BusinessContext
from app.models import (
    Customer,
    DocumentKind,
    DocumentLine,
    Invoice,
    InvoiceStatus,
    Payment,
    Product,
    Quote,
    QuoteStatus,
    Refund,
    RefundStatus,
)
from app.schemas.common import Page
from app.schemas.document import (
    InvoiceIn,
    InvoiceListItem,
    InvoiceOut,
    InvoiceStatusFilter,
    InvoiceSummary,
    LineIn,
    PaymentIn,
    QuoteIn,
    QuoteListItem,
    QuoteOut,
    QuoteStatusFilter,
    VatLine,
)
from app.services import audit, plans
from app.services.formatting import format_zar
from app.services.numbering import next_number
from app.services.totals import ZERO, LineInput, Totals, calculate, vat_rate_for

SA_TZ = ZoneInfo("Africa/Johannesburg")
QUOTE_VALID_DAYS = 30
# SARS: a "full" tax invoice above R5 000 must show the recipient's address.
FULL_TAX_INVOICE_THRESHOLD = Decimal("5000.00")
DocType = Literal["quote", "invoice"]


class DocumentError(Exception):
    """A request that's well-formed but not allowed in the document's current state."""

    def __init__(self, message: str, status_code: int = 409) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class NotFoundError(Exception):
    pass


def today_sa() -> date:
    return datetime.now(SA_TZ).date()


def _now() -> datetime:
    return datetime.now(UTC)


# --- effective status ---------------------------------------------------------------


def quote_status(q: Quote, today: date) -> str:
    if q.status is QuoteStatus.sent and q.valid_until < today:
        return "expired"
    return q.status.value


def invoice_status(i: Invoice, today: date) -> str:
    if i.status in (InvoiceStatus.sent, InvoiceStatus.partially_paid) and i.due_date < today:
        return "overdue"
    return i.status.value


def days_overdue(i: Invoice, today: date) -> int:
    return (today - i.due_date).days if invoice_status(i, today) == "overdue" else 0


# --- lines & totals -----------------------------------------------------------------


async def _check_refs(
    session: AsyncSession, ctx: BusinessContext, customer_id: uuid.UUID, lines: Sequence[LineIn]
) -> Customer:
    """The customer and every referenced product must belong to this business."""
    customer = (
        await session.execute(
            select(Customer).where(
                Customer.id == customer_id, Customer.business_id == ctx.business_id
            )
        )
    ).scalar_one_or_none()
    if customer is None:
        raise DocumentError("Customer not found", 422)

    product_ids = {line.product_id for line in lines if line.product_id}
    if product_ids:
        found = set(
            (
                await session.execute(
                    select(Product.id).where(
                        Product.id.in_(product_ids), Product.business_id == ctx.business_id
                    )
                )
            ).scalars()
        )
        if found != product_ids:
            raise DocumentError("Product not found", 422)
    return customer


def _build_lines(
    ctx: BusinessContext, lines: Sequence[LineIn]
) -> tuple[list[DocumentLine], Totals]:
    rates = [
        vat_rate_for(
            business_vat_registered=ctx.business.vat_registered,
            line_vat_applicable=line.vat_applicable,
        )
        for line in lines
    ]
    totals = calculate(
        [
            LineInput(
                qty=ln.qty, unit_price=ln.unit_price, discount_pct=ln.discount_pct, vat_rate=r
            )
            for ln, r in zip(lines, rates, strict=True)
        ]
    )
    built = [
        DocumentLine(
            business_id=ctx.business_id,
            position=i,
            product_id=ln.product_id,
            description=ln.description,
            unit=ln.unit or None,
            qty=ln.qty,
            unit_price=ln.unit_price,
            discount_pct=ln.discount_pct,
            vat_rate=rate,
            line_total=total,
        )
        for i, (ln, rate, total) in enumerate(zip(lines, rates, totals.line_totals, strict=True))
    ]
    return built, totals


def _totals_of(lines: Sequence[DocumentLine]) -> Totals:
    return calculate(
        [
            LineInput(
                qty=ln.qty,
                unit_price=ln.unit_price,
                discount_pct=ln.discount_pct,
                vat_rate=ln.vat_rate,
            )
            for ln in lines
        ]
    )


def _vat_lines(lines: Sequence[DocumentLine]) -> list[VatLine]:
    return [
        VatLine(rate=b.rate, net=b.net, vat=b.vat)
        for b in _totals_of(lines).vat_breakdown
        if b.rate > 0
    ]


def vat_breakdown(lines: Sequence[DocumentLine]) -> list[VatLine]:
    """Net and VAT per rate, zero-rated included, rounded exactly as the document shows them."""
    return [VatLine(rate=b.rate, net=b.net, vat=b.vat) for b in _totals_of(lines).vat_breakdown]


def _apply(doc: Quote | Invoice, lines: list[DocumentLine], totals: Totals) -> None:
    doc.lines = lines
    doc.subtotal = totals.subtotal
    doc.vat_total = totals.vat_total
    doc.total = totals.total


# --- serialisation ------------------------------------------------------------------


def quote_out(q: Quote, today: date | None = None) -> QuoteOut:
    today = today or today_sa()
    data = {c: getattr(q, c) for c in QuoteOut.model_fields if hasattr(q, c)}
    data.update(status=quote_status(q, today), vat_breakdown=_vat_lines(q.lines))
    return QuoteOut.model_validate(data)


def invoice_out(i: Invoice, today: date | None = None) -> InvoiceOut:
    today = today or today_sa()
    data = {c: getattr(i, c) for c in InvoiceOut.model_fields if hasattr(i, c)}
    data.update(
        status=invoice_status(i, today),
        days_overdue=days_overdue(i, today),
        vat_breakdown=_vat_lines(i.lines),
        credit_notes=[
            {
                "id": c.id,
                "number": c.number,
                "issue_date": c.issue_date,
                "total": c.total,
                "reason": c.reason,
            }
            for c in i.credit_notes
        ],
    )
    return InvoiceOut.model_validate(data)


# --- loading ------------------------------------------------------------------------


def _quote_query(ctx: BusinessContext) -> Select[Quote]:
    return quote_query_for(ctx.business_id)


def _invoice_query(ctx: BusinessContext) -> Select[Invoice]:
    return invoice_query_for(ctx.business_id)


def quote_query_for(business_id: uuid.UUID) -> Select[Quote]:
    """Tenant-scoped quote query, for callers without a signed-in user (worker, share links)."""
    return (
        select(Quote)
        .where(Quote.business_id == business_id)
        .options(selectinload(Quote.lines), selectinload(Quote.customer))
    )


def invoice_query_for(business_id: uuid.UUID) -> Select[Invoice]:
    return (
        select(Invoice)
        .where(Invoice.business_id == business_id)
        .options(
            selectinload(Invoice.lines),
            selectinload(Invoice.customer),
            selectinload(Invoice.payments),
            selectinload(Invoice.credit_notes),
        )
    )


async def get_quote(
    session: AsyncSession,
    ctx: BusinessContext,
    quote_id: uuid.UUID,
    *,
    lock: bool = False,
    fresh: bool = False,
) -> Quote:
    stmt = _quote_query(ctx).where(Quote.id == quote_id)
    if fresh:
        stmt = stmt.execution_options(populate_existing=True)
    if lock:
        stmt = stmt.with_for_update(of=Quote)
    q = (await session.execute(stmt)).scalar_one_or_none()
    if q is None:
        raise NotFoundError
    return q


async def get_invoice(
    session: AsyncSession,
    ctx: BusinessContext,
    invoice_id: uuid.UUID,
    *,
    lock: bool = False,
    fresh: bool = False,
) -> Invoice:
    stmt = _invoice_query(ctx).where(Invoice.id == invoice_id)
    if fresh:
        stmt = stmt.execution_options(populate_existing=True)
    if lock:
        stmt = stmt.with_for_update(of=Invoice)
    i = (await session.execute(stmt)).scalar_one_or_none()
    if i is None:
        raise NotFoundError
    return i


async def _reload_quote(session: AsyncSession, ctx: BusinessContext, quote_id: uuid.UUID) -> Quote:
    # Re-read lines/payments as committed (not expire_all: that would expire ctx.business).
    return await get_quote(session, ctx, quote_id, fresh=True)


async def _reload_invoice(
    session: AsyncSession, ctx: BusinessContext, invoice_id: uuid.UUID
) -> Invoice:
    return await get_invoice(session, ctx, invoice_id, fresh=True)


def _audit(
    session: AsyncSession,
    ctx: BusinessContext,
    action: str,
    doc: Quote | Invoice,
    data: dict[str, Any] | None = None,
) -> None:
    audit.record(
        session,
        action=action,
        entity_type=type(doc).__name__.lower(),
        entity_id=doc.id,
        business_id=ctx.business_id,
        user_id=ctx.user.id,
        data=data,
    )


# --- quotes -------------------------------------------------------------------------


async def create_quote(session: AsyncSession, ctx: BusinessContext, data: QuoteIn) -> Quote:
    await _check_refs(session, ctx, data.customer_id, data.lines)
    issue = data.issue_date or today_sa()
    quote = Quote(
        business_id=ctx.business_id,
        customer_id=data.customer_id,
        status=QuoteStatus.draft,
        issue_date=issue,
        valid_until=data.valid_until or issue + timedelta(days=QUOTE_VALID_DAYS),
        notes=data.notes,
        terms=data.terms,
    )
    _apply(quote, *_build_lines(ctx, data.lines))
    session.add(quote)
    await session.flush()
    _audit(session, ctx, "quote.created", quote)
    await session.commit()
    return await _reload_quote(session, ctx, quote.id)


async def update_quote(
    session: AsyncSession, ctx: BusinessContext, quote_id: uuid.UUID, data: QuoteIn
) -> Quote:
    quote = await get_quote(session, ctx, quote_id, lock=True)
    if quote.status is not QuoteStatus.draft:
        raise DocumentError("Only draft quotes can be edited. Duplicate it to make changes.")
    await _check_refs(session, ctx, data.customer_id, data.lines)
    quote.customer_id = data.customer_id
    quote.issue_date = data.issue_date or quote.issue_date
    quote.valid_until = data.valid_until or quote.issue_date + timedelta(days=QUOTE_VALID_DAYS)
    quote.notes, quote.terms = data.notes, data.terms
    _apply(quote, *_build_lines(ctx, data.lines))
    _audit(session, ctx, "quote.updated", quote)
    await session.commit()
    return await _reload_quote(session, ctx, quote.id)


async def delete_quote(session: AsyncSession, ctx: BusinessContext, quote_id: uuid.UUID) -> None:
    quote = await get_quote(session, ctx, quote_id, lock=True)
    if quote.status is not QuoteStatus.draft:
        raise DocumentError("Only draft quotes can be deleted.")
    await session.delete(quote)
    _audit(session, ctx, "quote.deleted", quote)
    await session.commit()


async def send_quote(session: AsyncSession, ctx: BusinessContext, quote_id: uuid.UUID) -> Quote:
    quote = await get_quote(session, ctx, quote_id, lock=True)
    if quote.status is not QuoteStatus.draft:
        raise DocumentError("This quote has already been sent.")
    if not quote.lines:
        raise DocumentError("Add at least one line before sending.", 422)
    await plans.check_quota(session, ctx.business, "documents")
    quote.number = await next_number(session, ctx.business, DocumentKind.quote)
    quote.status = QuoteStatus.sent
    quote.sent_at = _now()
    _audit(session, ctx, "quote.sent", quote, {"number": quote.number})
    await session.commit()
    return await _reload_quote(session, ctx, quote.id)


async def set_quote_outcome(
    session: AsyncSession,
    ctx: BusinessContext,
    quote_id: uuid.UUID,
    outcome: Literal["accepted", "declined"],
) -> Quote:
    quote = await get_quote(session, ctx, quote_id, lock=True)
    allowed = {QuoteStatus.sent, QuoteStatus.accepted, QuoteStatus.declined}
    if quote.status not in allowed:
        raise DocumentError(
            "Send the quote first."
            if quote.status is QuoteStatus.draft
            else "This quote has already been invoiced."
        )
    if outcome == "accepted":
        quote.status, quote.accepted_at, quote.declined_at = QuoteStatus.accepted, _now(), None
    else:
        quote.status, quote.declined_at, quote.accepted_at = QuoteStatus.declined, _now(), None
    _audit(session, ctx, f"quote.{outcome}", quote)
    await session.commit()
    return await _reload_quote(session, ctx, quote.id)


def _copy_lines(
    ctx: BusinessContext, lines: Sequence[DocumentLine]
) -> tuple[list[DocumentLine], Totals]:
    """Copy lines keeping each line's original VAT treatment."""
    copied = [
        LineIn(
            product_id=ln.product_id,
            description=ln.description,
            unit=ln.unit,
            qty=ln.qty,
            unit_price=ln.unit_price,
            discount_pct=ln.discount_pct,
            vat_applicable=ln.vat_rate > 0,
        )
        for ln in lines
    ]
    return _build_lines(ctx, copied)


async def convert_quote(
    session: AsyncSession, ctx: BusinessContext, quote_id: uuid.UUID
) -> Invoice:
    quote = await get_quote(session, ctx, quote_id, lock=True)
    if quote.status not in (QuoteStatus.sent, QuoteStatus.accepted):
        raise DocumentError(
            "This quote has already been invoiced."
            if quote.status is QuoteStatus.converted
            else "Only sent or accepted quotes can be turned into an invoice."
        )
    issue = today_sa()
    invoice = Invoice(
        business_id=ctx.business_id,
        customer_id=quote.customer_id,
        status=InvoiceStatus.draft,
        issue_date=issue,
        due_date=issue + timedelta(days=ctx.business.payment_terms_days),
        notes=quote.notes,
        terms=quote.terms,
        source_quote_id=quote.id,
    )
    _apply(invoice, *_copy_lines(ctx, quote.lines))
    invoice.balance = invoice.total
    session.add(invoice)
    await session.flush()
    quote.status = QuoteStatus.converted
    quote.converted_invoice_id = invoice.id
    if quote.accepted_at is None:
        quote.accepted_at = _now()
    _audit(session, ctx, "quote.converted", quote, {"invoice_id": str(invoice.id)})
    await session.commit()
    return await _reload_invoice(session, ctx, invoice.id)


async def duplicate_quote(
    session: AsyncSession, ctx: BusinessContext, quote_id: uuid.UUID
) -> Quote:
    src = await get_quote(session, ctx, quote_id)
    issue = today_sa()
    quote = Quote(
        business_id=ctx.business_id,
        customer_id=src.customer_id,
        status=QuoteStatus.draft,
        issue_date=issue,
        valid_until=issue + timedelta(days=QUOTE_VALID_DAYS),
        notes=src.notes,
        terms=src.terms,
    )
    _apply(quote, *_copy_lines(ctx, src.lines))
    session.add(quote)
    await session.flush()
    _audit(session, ctx, "quote.created", quote, {"duplicated_from": str(src.id)})
    await session.commit()
    return await _reload_quote(session, ctx, quote.id)


def _quote_filter(status: QuoteStatusFilter, today: date) -> ColumnElement[bool]:
    sent_live = and_(Quote.status == QuoteStatus.sent, Quote.valid_until >= today)
    return {
        "draft": Quote.status == QuoteStatus.draft,
        "sent": sent_live,
        "accepted": Quote.status == QuoteStatus.accepted,
        "declined": Quote.status == QuoteStatus.declined,
        "expired": and_(Quote.status == QuoteStatus.sent, Quote.valid_until < today),
        "converted": Quote.status == QuoteStatus.converted,
        # Waiting on the customer or on us: worth following up.
        "open": or_(sent_live, Quote.status == QuoteStatus.accepted),
    }[status]


def _search(q: str | None, number_col: Any) -> ColumnElement[bool] | None:
    if not q or not q.strip():
        return None
    escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    pattern = f"%{escaped}%"
    return or_(number_col.ilike(pattern, escape="\\"), Customer.name.ilike(pattern, escape="\\"))


async def list_quotes(
    session: AsyncSession,
    ctx: BusinessContext,
    *,
    q: str | None,
    status: QuoteStatusFilter | None,
    customer_id: uuid.UUID | None,
    limit: int,
    offset: int,
) -> Page[QuoteListItem]:
    today = today_sa()
    stmt = (
        select(Quote, Customer.name)
        .join(Customer, Customer.id == Quote.customer_id)
        .where(Quote.business_id == ctx.business_id)
    )
    if status:
        stmt = stmt.where(_quote_filter(status, today))
    if customer_id:
        stmt = stmt.where(Quote.customer_id == customer_id)
    if (cond := _search(q, Quote.number)) is not None:
        stmt = stmt.where(cond)
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = await session.execute(
        stmt.order_by(Quote.issue_date.desc(), Quote.created_at.desc()).limit(limit).offset(offset)
    )
    items = [
        QuoteListItem(
            id=qt.id,
            number=qt.number,
            status=quote_status(qt, today),
            customer_id=qt.customer_id,
            customer_name=name,
            issue_date=qt.issue_date,
            valid_until=qt.valid_until,
            total=qt.total,
        )
        for qt, name in rows
    ]
    return Page[QuoteListItem](items=items, total=int(total), limit=limit, offset=offset)


# --- invoices -----------------------------------------------------------------------


async def create_invoice(session: AsyncSession, ctx: BusinessContext, data: InvoiceIn) -> Invoice:
    await _check_refs(session, ctx, data.customer_id, data.lines)
    issue = data.issue_date or today_sa()
    invoice = Invoice(
        business_id=ctx.business_id,
        customer_id=data.customer_id,
        status=InvoiceStatus.draft,
        issue_date=issue,
        due_date=data.due_date or issue + timedelta(days=ctx.business.payment_terms_days),
        notes=data.notes,
        terms=data.terms,
    )
    _apply(invoice, *_build_lines(ctx, data.lines))
    invoice.balance = invoice.total
    session.add(invoice)
    await session.flush()
    _audit(session, ctx, "invoice.created", invoice)
    await session.commit()
    return await _reload_invoice(session, ctx, invoice.id)


async def update_invoice(
    session: AsyncSession, ctx: BusinessContext, invoice_id: uuid.UUID, data: InvoiceIn
) -> Invoice:
    invoice = await get_invoice(session, ctx, invoice_id, lock=True)
    if invoice.status is not InvoiceStatus.draft:
        raise DocumentError(
            "Sent invoices can't be changed. Void it and issue a new one if nothing has been paid."
        )
    await _check_refs(session, ctx, data.customer_id, data.lines)
    invoice.customer_id = data.customer_id
    invoice.issue_date = data.issue_date or invoice.issue_date
    invoice.due_date = data.due_date or invoice.issue_date + timedelta(
        days=ctx.business.payment_terms_days
    )
    invoice.notes, invoice.terms = data.notes, data.terms
    _apply(invoice, *_build_lines(ctx, data.lines))
    invoice.balance = invoice.total
    _audit(session, ctx, "invoice.updated", invoice)
    await session.commit()
    return await _reload_invoice(session, ctx, invoice.id)


async def delete_invoice(
    session: AsyncSession, ctx: BusinessContext, invoice_id: uuid.UUID
) -> None:
    invoice = await get_invoice(session, ctx, invoice_id, lock=True)
    if invoice.status is not InvoiceStatus.draft:
        raise DocumentError("Only draft invoices can be deleted. Void a sent invoice instead.")
    if invoice.source_quote_id:
        # Give the quote back so it can be converted again.
        quote = await session.get(Quote, invoice.source_quote_id)
        if quote and quote.converted_invoice_id == invoice.id:
            quote.status = QuoteStatus.accepted
            quote.converted_invoice_id = None
    await session.delete(invoice)
    _audit(session, ctx, "invoice.deleted", invoice)
    await session.commit()


async def send_invoice(
    session: AsyncSession, ctx: BusinessContext, invoice_id: uuid.UUID
) -> Invoice:
    invoice = await get_invoice(session, ctx, invoice_id, lock=True)
    if invoice.status is not InvoiceStatus.draft:
        raise DocumentError("This invoice has already been sent.")
    if not invoice.lines:
        raise DocumentError("Add at least one line before sending.", 422)
    if (
        ctx.business.vat_registered
        and invoice.total > FULL_TAX_INVOICE_THRESHOLD
        and not (invoice.customer.address or "").strip()
    ):
        raise DocumentError(
            "Tax invoices over R5 000 must show the customer's address. "
            "Add it to the customer first.",
            422,
        )
    if ctx.business.vat_registered and not (ctx.business.address or "").strip():
        raise DocumentError(
            "Add your business address in Settings: it's required on tax invoices.", 422
        )

    await plans.check_quota(session, ctx.business, "documents")
    invoice.number = await next_number(session, ctx.business, DocumentKind.invoice)
    invoice.status = InvoiceStatus.sent
    invoice.sent_at = _now()
    invoice.balance = invoice.total - invoice.amount_paid
    if invoice.total == ZERO:
        invoice.status = InvoiceStatus.paid
    _audit(session, ctx, "invoice.sent", invoice, {"number": invoice.number})
    await session.commit()
    return await _reload_invoice(session, ctx, invoice.id)


async def void_invoice(
    session: AsyncSession, ctx: BusinessContext, invoice_id: uuid.UUID, reason: str
) -> Invoice:
    invoice = await get_invoice(session, ctx, invoice_id, lock=True)
    if invoice.status is InvoiceStatus.draft:
        raise DocumentError("Drafts can simply be deleted.")
    if invoice.status is InvoiceStatus.void:
        raise DocumentError("This invoice is already void.")
    if invoice.payments:
        raise DocumentError("Remove the payments on this invoice before voiding it.")
    if invoice.credit_notes:
        raise DocumentError("This invoice has credit notes, so it can't be voided.")
    invoice.status = InvoiceStatus.void
    invoice.voided_at = _now()
    invoice.void_reason = reason
    invoice.balance = ZERO
    _audit(session, ctx, "invoice.voided", invoice, {"reason": reason})
    await session.commit()
    return await _reload_invoice(session, ctx, invoice.id)


async def duplicate_invoice(
    session: AsyncSession, ctx: BusinessContext, invoice_id: uuid.UUID
) -> Invoice:
    src = await get_invoice(session, ctx, invoice_id)
    issue = today_sa()
    invoice = Invoice(
        business_id=ctx.business_id,
        customer_id=src.customer_id,
        status=InvoiceStatus.draft,
        issue_date=issue,
        due_date=issue + timedelta(days=ctx.business.payment_terms_days),
        notes=src.notes,
        terms=src.terms,
    )
    _apply(invoice, *_copy_lines(ctx, src.lines))
    invoice.balance = invoice.total
    session.add(invoice)
    await session.flush()
    _audit(session, ctx, "invoice.created", invoice, {"duplicated_from": str(src.id)})
    await session.commit()
    return await _reload_invoice(session, ctx, invoice.id)


def settle(invoice: Invoice) -> None:
    """Recompute balance and status from what's been paid and credited."""
    invoice.balance = invoice.total - invoice.amount_paid - invoice.amount_credited
    if invoice.balance == ZERO:
        paid_any = invoice.amount_paid > ZERO
        invoice.status = InvoiceStatus.paid if paid_any else InvoiceStatus.credited
    elif invoice.amount_paid > ZERO:
        invoice.status = InvoiceStatus.partially_paid
    else:
        invoice.status = InvoiceStatus.sent


async def record_payment(
    session: AsyncSession, ctx: BusinessContext, invoice_id: uuid.UUID, data: PaymentIn
) -> Invoice:
    # Row lock: two people recording the same EFT at once can't overpay the invoice.
    invoice = await get_invoice(session, ctx, invoice_id, lock=True)
    add_payment(session, ctx, invoice, data)
    await session.commit()
    return await _reload_invoice(session, ctx, invoice.id)


def add_payment(
    session: AsyncSession, ctx: BusinessContext, invoice: Invoice, data: PaymentIn
) -> Payment:
    """Validate and add a payment to a locked invoice. The caller commits."""
    if invoice.status is InvoiceStatus.draft:
        raise DocumentError("Mark the invoice as sent before recording a payment.")
    if invoice.status in (InvoiceStatus.void, InvoiceStatus.credited):
        raise DocumentError(f"This invoice is {invoice.status.value}.")
    if data.amount > invoice.balance:
        raise DocumentError(f"That's more than the {format_zar(invoice.balance)} still owed.", 422)
    paid_at = data.paid_at or today_sa()
    if paid_at > today_sa():
        raise DocumentError("Payment date can't be in the future.", 422)

    payment = Payment(
        business_id=ctx.business_id,
        invoice_id=invoice.id,
        customer_id=invoice.customer_id,
        amount=data.amount,
        method=data.method,
        reference=data.reference,
        paid_at=paid_at,
        recorded_by=ctx.user.id,
    )
    session.add(payment)
    invoice.amount_paid += data.amount
    settle(invoice)
    _audit(
        session,
        ctx,
        "payment.recorded",
        invoice,
        {"amount": str(data.amount), "method": data.method.value},
    )
    return payment


async def delete_payment(
    session: AsyncSession, ctx: BusinessContext, invoice_id: uuid.UUID, payment_id: uuid.UUID
) -> Invoice:
    invoice = await get_invoice(session, ctx, invoice_id, lock=True)
    payment = next((p for p in invoice.payments if p.id == payment_id), None)
    if payment is None:
        raise NotFoundError
    from app.services.refunds import has_refunds

    if await has_refunds(session, payment.id):
        raise DocumentError("Money from this payment was already returned, so it can't be removed.")
    invoice.payments.remove(payment)
    invoice.amount_paid -= payment.amount
    settle(invoice)
    _audit(session, ctx, "payment.deleted", invoice, {"amount": str(payment.amount)})
    await session.commit()
    return await _reload_invoice(session, ctx, invoice.id)


_OPEN = (InvoiceStatus.sent, InvoiceStatus.partially_paid)


def _invoice_filter(status: InvoiceStatusFilter, today: date) -> ColumnElement[bool]:
    return {
        "draft": Invoice.status == InvoiceStatus.draft,
        "unpaid": Invoice.status.in_(_OPEN),
        "overdue": and_(Invoice.status.in_(_OPEN), Invoice.due_date < today),
        "partially_paid": Invoice.status == InvoiceStatus.partially_paid,
        "paid": Invoice.status == InvoiceStatus.paid,
        "credited": Invoice.status == InvoiceStatus.credited,
        "void": Invoice.status == InvoiceStatus.void,
    }[status]


InvoiceSort = Literal["-issue_date", "issue_date", "due_date", "-due_date", "-total", "-balance"]
_INVOICE_SORT: dict[str, ColumnElement[Any]] = {
    "-issue_date": Invoice.issue_date.desc(),
    "issue_date": Invoice.issue_date.asc(),
    "due_date": Invoice.due_date.asc(),
    "-due_date": Invoice.due_date.desc(),
    "-total": Invoice.total.desc(),
    "-balance": Invoice.balance.desc(),
}


async def list_invoices(
    session: AsyncSession,
    ctx: BusinessContext,
    *,
    q: str | None,
    status: InvoiceStatusFilter | None,
    customer_id: uuid.UUID | None,
    sort: InvoiceSort,
    limit: int,
    offset: int,
) -> Page[InvoiceListItem]:
    today = today_sa()
    stmt = (
        select(Invoice, Customer.name)
        .join(Customer, Customer.id == Invoice.customer_id)
        .where(Invoice.business_id == ctx.business_id)
    )
    if status:
        stmt = stmt.where(_invoice_filter(status, today))
    if customer_id:
        stmt = stmt.where(Invoice.customer_id == customer_id)
    if (cond := _search(q, Invoice.number)) is not None:
        stmt = stmt.where(cond)
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = await session.execute(
        stmt.order_by(_INVOICE_SORT[sort], Invoice.created_at.desc()).limit(limit).offset(offset)
    )
    items = [
        InvoiceListItem(
            id=inv.id,
            number=inv.number,
            status=invoice_status(inv, today),
            customer_id=inv.customer_id,
            customer_name=name,
            issue_date=inv.issue_date,
            due_date=inv.due_date,
            days_overdue=days_overdue(inv, today),
            total=inv.total,
            balance=inv.balance,
        )
        for inv, name in rows
    ]
    return Page[InvoiceListItem](items=items, total=int(total), limit=limit, offset=offset)


async def invoice_summary(
    session: AsyncSession, ctx: BusinessContext, customer_id: uuid.UUID | None = None
) -> InvoiceSummary:
    today = today_sa()
    scope = [Invoice.business_id == ctx.business_id]
    if customer_id:
        scope.append(Invoice.customer_id == customer_id)
    open_ = and_(*scope, Invoice.status.in_(_OPEN))
    overdue = and_(open_, Invoice.due_date < today)

    async def agg(expr: Any, where: ColumnElement[bool]) -> Any:
        return (await session.execute(select(expr).where(where))).scalar_one()

    pay_scope = [
        Payment.business_id == ctx.business_id,
        Payment.paid_at > today - timedelta(days=30),
    ]
    if customer_id:
        pay_scope.append(Payment.customer_id == customer_id)
    paid_30 = (
        await session.execute(select(func.coalesce(func.sum(Payment.amount), 0)).where(*pay_scope))
    ).scalar_one()
    back_scope = [
        Refund.business_id == ctx.business_id,
        Refund.status == RefundStatus.succeeded,
        Refund.effective_on > today - timedelta(days=30),
    ]
    if customer_id:
        back_scope.append(Refund.customer_id == customer_id)
    paid_30 -= (
        await session.execute(select(func.coalesce(func.sum(Refund.amount), 0)).where(*back_scope))
    ).scalar_one()

    return InvoiceSummary(
        outstanding=await agg(func.coalesce(func.sum(Invoice.balance), 0), open_),
        overdue=await agg(func.coalesce(func.sum(Invoice.balance), 0), overdue),
        unpaid_count=await agg(func.count(), open_),
        overdue_count=await agg(func.count(), overdue),
        draft_count=await agg(func.count(), and_(*scope, Invoice.status == InvoiceStatus.draft)),
        paid_last_30_days=paid_30,
    )


async def customer_has_documents(session: AsyncSession, customer_id: uuid.UUID) -> bool:
    for model in (Invoice, Quote):
        exists = await session.execute(
            select(model.id).where(model.customer_id == customer_id).limit(1)
        )
        if exists.first():
            return True
    return False


# --- preview (unsaved) --------------------------------------------------------------


async def preview_document(
    session: AsyncSession, ctx: BusinessContext, kind: DocType, data: QuoteIn | InvoiceIn
) -> Quote | Invoice:
    """Build a transient document for the live preview. Never added to the session."""
    customer = await _check_refs(session, ctx, data.customer_id, data.lines)
    issue = data.issue_date or today_sa()
    lines, totals = _build_lines(ctx, data.lines)
    doc: Quote | Invoice
    if kind == "quote":
        assert isinstance(data, QuoteIn)  # noqa: S101
        doc = Quote(
            status=QuoteStatus.draft,
            issue_date=issue,
            valid_until=data.valid_until or issue + timedelta(days=QUOTE_VALID_DAYS),
        )
    else:
        assert isinstance(data, InvoiceIn)  # noqa: S101
        doc = Invoice(
            status=InvoiceStatus.draft,
            issue_date=issue,
            due_date=data.due_date or issue + timedelta(days=ctx.business.payment_terms_days),
            amount_paid=ZERO,
            amount_credited=ZERO,
            balance=totals.total,
        )
        doc.payments = []
    doc.customer = customer
    doc.notes, doc.terms = data.notes, data.terms
    _apply(doc, lines, totals)
    # Keep the transient object (and its relationships) out of the unit of work.
    for obj in [doc, *lines]:
        if obj in session:
            session.expunge(obj)
    return doc
