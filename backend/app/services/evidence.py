"""The evidence pack for a chargeback or dispute: one ZIP per invoice (milestone 16).

Everything the owner would otherwise collect by hand: what was agreed, what was delivered and
signed for, what was paid, and what was said on WhatsApp. Only this business's own records.
"""

import io
import uuid
import zipfile
from dataclasses import dataclass
from datetime import UTC, date, datetime, time

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import BusinessContext
from app.models import (
    DeliveryNote,
    Invoice,
    Quote,
    Refund,
    RefundStatus,
    WaDirection,
    WhatsAppMessage,
)
from app.services import audit, deliveries, refunds, rendering
from app.services.documents import SA_TZ, get_invoice, quote_query_for
from app.services.formatting import format_date, format_qty, format_zar

_METHOD = {"eft": "EFT", "cash": "cash", "card": "card", "payment_link": "online payment"}
_RETURNED = {
    "refund": "Refunded",
    "chargeback": "Chargeback",
    "bank_reversal": "Payment reversed by the bank",
}


@dataclass
class Event:
    at: datetime | None
    day: str
    text: str


def _when(at: datetime) -> datetime:
    return (at if at.tzinfo else at.replace(tzinfo=UTC)).astimezone(SA_TZ)


def _event(at: datetime, text: str) -> Event:
    local = _when(at)
    return Event(local, f"{format_date(local.date())}, {local:%H:%M}", text)


def _day_end(d: date, minute: int) -> datetime:
    """Sort key for things recorded by date only: after that day's timed events."""
    return datetime.combine(d, time(23, minute), SA_TZ)


async def build(
    session: AsyncSession, ctx: BusinessContext, invoice_id: uuid.UUID
) -> tuple[bytes, str]:
    invoice = await get_invoice(session, ctx, invoice_id)
    quote = (
        await session.scalar(
            quote_query_for(ctx.business_id).where(Quote.id == invoice.source_quote_id)
        )
        if invoice.source_quote_id
        else None
    )
    notes = await deliveries.notes_for_invoice(session, ctx.business_id, invoice_id)
    returned = await refunds.for_invoice(session, ctx.business_id, invoice_id)
    messages = await _messages(session, ctx.business_id, invoice, quote)
    events = _timeline(invoice, quote, notes, returned, messages)

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "1-summary.pdf",
            await rendering.render_evidence_pdf(ctx.business, invoice, events, messages),
        )
        z.writestr(
            f"2-{invoice.number}.pdf", await rendering.render_pdf("invoice", ctx.business, invoice)
        )
        if quote is not None:
            z.writestr(
                f"3-{quote.number}.pdf", await rendering.render_pdf("quote", ctx.business, quote)
            )
        for n in notes:
            if n.status.value == "cancelled":
                continue
            folder = f"deliveries/{n.number}"
            z.writestr(
                f"{folder}/{n.number}.pdf", await rendering.render_delivery_pdf(ctx.business, n)
            )
            for i, f in enumerate(await deliveries.files_of(session, n.id), start=1):
                data, _ = await deliveries.file_data(session, ctx.business_id, n.id, f.id)
                z.writestr(f"{folder}/{i}-{f.kind}.jpg", data)
    audit.record(
        session,
        action="invoice.evidence_exported",
        entity_type="invoice",
        entity_id=invoice.id,
        business_id=ctx.business_id,
        user_id=ctx.user.id,
        data={"number": invoice.number},
    )
    await session.commit()
    return out.getvalue(), f"Evidence-{invoice.number}.zip"


async def _messages(
    session: AsyncSession, business_id: uuid.UUID, invoice: Invoice, quote: Quote | None
) -> list[WhatsAppMessage]:
    """The conversation with this customer, from just before the quote or invoice went out."""
    start = min(d.created_at for d in (invoice, quote) if d is not None)
    return list(
        (
            await session.execute(
                select(WhatsAppMessage)
                .where(
                    WhatsAppMessage.business_id == business_id,
                    WhatsAppMessage.customer_id == invoice.customer_id,
                    WhatsAppMessage.created_at >= start,
                )
                .order_by(WhatsAppMessage.created_at)
                .limit(1000)
            )
        ).scalars()
    )


def _timeline(
    invoice: Invoice,
    quote: Quote | None,
    notes: list[DeliveryNote],
    returned: list[Refund],
    messages: list[WhatsAppMessage],
) -> list[Event]:
    events: list[Event] = []
    if quote is not None:
        if quote.sent_at:
            events.append(_event(quote.sent_at, f"Quote {quote.number} sent"))
        if quote.accepted_at:
            events.append(_event(quote.accepted_at, f"Quote {quote.number} accepted"))
    if invoice.sent_at:
        events.append(
            _event(
                invoice.sent_at,
                f"Invoice {invoice.number} issued for {format_zar(invoice.total)}",
            )
        )
    for m in messages:
        if m.doc_id is None or m.direction is not WaDirection.outbound or not m.read_at:
            continue
        events.append(_event(m.read_at, f"Customer read the WhatsApp message about {m.doc_label}"))
    for n in notes:
        if n.delivered_at and n.status.value != "cancelled":
            goods = ", ".join(
                f"{format_qty(ln.qty_delivered or ln.qty_ordered)} x "
                f"{ln.description.splitlines()[0][:60]}"
                for ln in n.lines
            )
            signed = f", signed for by {n.signed_by_name}" if n.signed_by_name else ""
            events.append(_event(n.delivered_at, f"{n.number} delivered{signed}: {goods}"))
        if n.customer_confirmed_at:
            events.append(
                _event(n.customer_confirmed_at, f"Customer confirmed receiving {n.number}")
            )
    # Payments and refunds are recorded by date, without a time.
    for p in invoice.payments:
        how = _METHOD.get(p.method.value, "payment")
        ref = f" (reference {p.reference})" if p.reference else ""
        events.append(
            Event(
                _day_end(p.paid_at, 58),
                format_date(p.paid_at),
                f"{format_zar(p.amount)} paid by {how}{ref}",
            )
        )
    for r in returned:
        if r.status is RefundStatus.succeeded and r.effective_on:
            events.append(
                Event(
                    _day_end(r.effective_on, 59),
                    format_date(r.effective_on),
                    f"{_RETURNED[r.kind.value]}: {format_zar(r.amount)}. {r.reason}",
                )
            )
    return sorted(events, key=lambda e: e.at or datetime.min.replace(tzinfo=UTC))
