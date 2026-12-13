"""The "Needs attention" queue: only what a person has to decide (milestone 14)."""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import BankTransaction, DeliveryNote, DeliveryStatus, Invoice, Refund, RefundStatus
from app.services import deliveries, payments
from app.services.documents import invoice_query_for
from app.services.formatting import format_qty, format_zar
from app.services.totals import LineInput, calculate

Kind = Literal["disputed", "check_photo", "short_delivery", "payment", "refund", "bank"]


@dataclass
class Item:
    kind: Kind
    title: str
    detail: str
    href: str
    invoice_id: uuid.UUID | None = None
    delivery_note_id: uuid.UUID | None = None
    amount: Decimal | None = None
    at: datetime | date | None = None


async def queue(session: AsyncSession, business_id: uuid.UUID) -> list[Item]:
    items: list[Item] = []
    flagged = (
        await session.execute(
            deliveries.query_for(business_id)
            .where(
                DeliveryNote.needs_check.is_(True)
                | (DeliveryNote.status == DeliveryStatus.disputed)
            )
            .order_by(DeliveryNote.created_at.desc())
        )
    ).scalars()
    for n in flagged:
        who = n.customer.name
        disputed = n.status is DeliveryStatus.disputed
        items.append(
            Item(
                "disputed" if disputed else "check_photo",
                f"{who} reported a problem with {n.number}"
                if disputed
                else f"Check the photo of {n.number} ({who})",
                (n.exception_reason or "Contact the customer, then mark it as sorted out.")
                if disputed
                else "Were any quantities changed by hand? Confirm what was delivered.",
                f"/deliveries/{n.id}",
                n.invoice_id,
                n.id,
                at=n.delivered_at,
            )
        )
    items += await _short_deliveries(session, business_id)
    for link in await payments.attention_links(session, business_id):
        items.append(
            Item(
                "payment",
                "An online payment needs a look",
                link.note or "The amount paid doesn't match what was owed.",
                f"/invoices/{link.invoice_id}",
                link.invoice_id,
                amount=link.amount_received,
                at=link.paid_at,
            )
        )
    for refund, number in (
        await session.execute(
            select(Refund, Invoice.number)
            .join(Invoice, Invoice.id == Refund.invoice_id)
            .where(Refund.business_id == business_id, Refund.status == RefundStatus.pending)
            .order_by(Refund.created_at)
        )
    ).all():
        items.append(
            Item(
                "refund",
                f"Refund of {format_zar(refund.amount)} on {number} isn't confirmed yet",
                "Yoco hasn't confirmed it. If this takes more than a day, check your Yoco app.",
                f"/invoices/{refund.invoice_id}",
                refund.invoice_id,
                amount=refund.amount,
                at=refund.created_at,
            )
        )
    unmatched = await session.scalar(
        select(func.count())
        .select_from(BankTransaction)
        .where(BankTransaction.business_id == business_id, BankTransaction.status == "review")
    )
    if unmatched:
        items.append(
            Item(
                "bank",
                f"{unmatched} bank deposit{'' if unmatched == 1 else 's'} to match",
                "Confirm which invoices they pay.",
                "/bank",
            )
        )
    return items


async def _short_deliveries(session: AsyncSession, business_id: uuid.UUID) -> list[Item]:
    # Only orders where something came up short can have a shortfall.
    partial = select(DeliveryNote.invoice_id).where(
        DeliveryNote.business_id == business_id,
        DeliveryNote.status == DeliveryStatus.partially_delivered,
    )
    invoices = list(
        (
            await session.execute(invoice_query_for(business_id).where(Invoice.id.in_(partial)))
        ).scalars()
    )
    if not invoices:
        return []
    by_invoice: dict[uuid.UUID, list[DeliveryNote]] = defaultdict(list)
    for n in (
        await session.execute(
            deliveries.query_for(business_id).where(
                DeliveryNote.invoice_id.in_([i.id for i in invoices])
            )
        )
    ).scalars():
        by_invoice[n.invoice_id].append(n)
    items = []
    for inv in invoices:
        shortfall = deliveries.closure_of(inv, by_invoice[inv.id]).shortfall
        if not shortfall:
            continue
        lines = [ln for ln in inv.lines if ln.id in shortfall]
        value = calculate(
            [
                LineInput(shortfall[ln.id], ln.unit_price, ln.discount_pct, ln.vat_rate)
                for ln in lines
            ]
        ).total
        names = ", ".join(
            f"{format_qty(shortfall[ln.id])} x {ln.description.splitlines()[0][:40]}"
            for ln in lines[:3]
        )
        items.append(
            Item(
                "short_delivery",
                f"Short delivery on {inv.number} ({inv.customer.name})",
                f"Not delivered: {names}. Credit {format_zar(value)} or deliver the rest.",
                f"/invoices/{inv.id}",
                inv.id,
                amount=value,
            )
        )
    return items
