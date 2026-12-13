"""Delivery notes: issuing, proof of delivery, and closing orders (milestones 13 and 14).

issued -> out_for_delivery -> delivered | partially_delivered;  disputed when the customer
reports a problem. Proof comes in three ways:
- screen: whoever opens the QR link signs on the phone (quantities, name, photo, location),
- photo: the signed paper note is photographed; the QR code says which note it is. Nobody has
  compared quantities yet, so it's marked `needs_check` until the owner or customer confirms,
- office: someone records it in the app.
"""

import hashlib
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from sqlalchemy import Select, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.deps import BusinessContext
from app.models import (
    Business,
    CreditNote,
    Customer,
    DeliveryFile,
    DeliveryNote,
    DeliveryNoteLine,
    DeliveryStatus,
    DocumentKind,
    Invoice,
    InvoiceStatus,
)
from app.schemas.document import CreditNoteIn, LineIn
from app.services import audit, closure, credit_notes
from app.services.delivery_qr import clean_image, parse_token
from app.services.documents import DocumentError, NotFoundError, get_invoice, today_sa
from app.services.formatting import format_qty
from app.services.numbering import next_number

ZERO = Decimal("0")
MAX_FILES = 12
WAITING = (DeliveryStatus.issued, DeliveryStatus.out_for_delivery)
DONE = (DeliveryStatus.delivered, DeliveryStatus.partially_delivered, DeliveryStatus.disputed)
Filter = Literal["all", "waiting", "delivered", "attention"]


def _now() -> datetime:
    return datetime.now(UTC)


def query_for(business_id: uuid.UUID) -> Select[DeliveryNote]:
    return (
        select(DeliveryNote)
        .where(DeliveryNote.business_id == business_id)
        .options(
            selectinload(DeliveryNote.lines),
            selectinload(DeliveryNote.customer),
            selectinload(DeliveryNote.invoice),
        )
    )


async def get_note(
    session: AsyncSession, business_id: uuid.UUID, note_id: uuid.UUID, *, lock: bool = False
) -> DeliveryNote:
    stmt = query_for(business_id).where(DeliveryNote.id == note_id)
    if lock:
        stmt = stmt.with_for_update(of=DeliveryNote).execution_options(populate_existing=True)
    note = (await session.execute(stmt)).scalar_one_or_none()
    if note is None:
        raise NotFoundError
    return note


async def note_by_token(
    session: AsyncSession, token: str, *, lock: bool = False
) -> tuple[Business, DeliveryNote]:
    """For the public link: the signed token is the permission, for this one note only."""
    note_id = parse_token(token)
    if note_id is None:
        raise NotFoundError
    business_id = await session.scalar(
        select(DeliveryNote.business_id).where(DeliveryNote.id == note_id)
    )
    if business_id is None:
        raise NotFoundError
    business = await session.get(Business, business_id)
    assert business is not None  # noqa: S101 - FK guarantees it
    return business, await get_note(session, business_id, note_id, lock=lock)


def _audit(
    session: AsyncSession,
    note: DeliveryNote,
    action: str,
    user_id: uuid.UUID | None,
    data: dict[str, str] | None = None,
) -> None:
    audit.record(
        session,
        action=f"delivery.{action}",
        entity_type="delivery_note",
        entity_id=note.id,
        business_id=note.business_id,
        user_id=user_id,
        data={"number": note.number, **(data or {})},
    )


# --- issuing --------------------------------------------------------------------------


async def notes_for_invoice(
    session: AsyncSession, business_id: uuid.UUID, invoice_id: uuid.UUID
) -> list[DeliveryNote]:
    return list(
        (
            await session.execute(
                query_for(business_id)
                .where(DeliveryNote.invoice_id == invoice_id)
                .order_by(DeliveryNote.created_at, DeliveryNote.number)
            )
        ).scalars()
    )


def remaining(invoice: Invoice, notes: Sequence[DeliveryNote]) -> dict[uuid.UUID, Decimal]:
    """Per invoice line: what isn't delivered, credited or already on its way."""
    used: dict[uuid.UUID, Decimal] = {}
    for n in notes:
        if n.status is DeliveryStatus.cancelled:
            continue
        for ln in n.lines:
            qty = ln.qty_ordered if n.status in WAITING else (ln.qty_delivered or ZERO)
            used[ln.document_line_id] = used.get(ln.document_line_id, ZERO) + qty + ln.qty_credited
    return {ln.id: max(ZERO, ln.qty - used.get(ln.id, ZERO)) for ln in invoice.lines}


async def create_note(
    session: AsyncSession,
    ctx: BusinessContext,
    invoice_id: uuid.UUID,
    wanted: dict[uuid.UUID, Decimal] | None,
    deliver_to: str | None,
    instructions: str | None,
) -> DeliveryNote:
    # The invoice lock stops two notes being issued for the same remaining goods.
    invoice = await get_invoice(session, ctx, invoice_id, lock=True)
    if invoice.status in (InvoiceStatus.draft, InvoiceStatus.void, InvoiceStatus.credited):
        raise DocumentError(
            "Mark the invoice as sent before making a delivery note."
            if invoice.status is InvoiceStatus.draft
            else f"This invoice is {invoice.status.value}."
        )
    left = remaining(invoice, await notes_for_invoice(session, ctx.business_id, invoice.id))
    if wanted is None:
        wanted = dict(left)
    if set(wanted) - set(left):
        raise DocumentError("That line isn't on this invoice.", 422)
    wanted = {k: v for k, v in wanted.items() if v > ZERO}
    if not wanted:
        raise DocumentError(
            "Choose at least one item to deliver."
            if any(v > ZERO for v in left.values())
            else "Everything on this invoice is already on a delivery note."
        )
    lines = []
    for ln in invoice.lines:
        qty = wanted.get(ln.id)
        if qty is None:
            continue
        if qty > left[ln.id]:
            name = ln.description.splitlines()[0][:60]
            raise DocumentError(
                f"Only {format_qty(left[ln.id])} of '{name}' is left to deliver.", 422
            )
        lines.append(
            DeliveryNoteLine(
                document_line_id=ln.id,
                position=ln.position,
                description=ln.description,
                unit=ln.unit,
                qty_ordered=qty,
                qty_credited=ZERO,
            )
        )
    note = DeliveryNote(
        business_id=ctx.business_id,
        invoice_id=invoice.id,
        customer_id=invoice.customer_id,
        number=await next_number(session, ctx.business, DocumentKind.delivery_note),
        status=DeliveryStatus.issued,
        issue_date=today_sa(),
        deliver_to=deliver_to or invoice.customer.address,
        instructions=instructions,
        created_by=ctx.user.id,
        lines=lines,
    )
    session.add(note)
    await session.flush()
    _audit(session, note, "issued", ctx.user.id, {"invoice": invoice.number or ""})
    await session.commit()
    return await get_note(session, ctx.business_id, note.id)


async def set_out_for_delivery(
    session: AsyncSession, ctx: BusinessContext, note_id: uuid.UUID
) -> DeliveryNote:
    note = await get_note(session, ctx.business_id, note_id, lock=True)
    if note.status is not DeliveryStatus.issued:
        raise DocumentError("Only a newly issued delivery note can go out for delivery.")
    note.status = DeliveryStatus.out_for_delivery
    _audit(session, note, "dispatched", ctx.user.id)
    await session.commit()
    return await get_note(session, ctx.business_id, note_id)


async def cancel_note(
    session: AsyncSession, ctx: BusinessContext, note_id: uuid.UUID
) -> DeliveryNote:
    note = await get_note(session, ctx.business_id, note_id, lock=True)
    if note.status not in WAITING:
        raise DocumentError("Only a note that hasn't been delivered can be cancelled.")
    note.status = DeliveryStatus.cancelled
    _audit(session, note, "cancelled", ctx.user.id)
    await session.commit()
    return await get_note(session, ctx.business_id, note_id)


# --- proof of delivery ----------------------------------------------------------------


@dataclass
class Proof:
    captured_by: Literal["screen", "photo", "office"]
    quantities: dict[uuid.UUID, Decimal] | None = None  # note line -> delivered; None = all
    signed_by: str | None = None
    gps: tuple[Decimal, Decimal] | None = None
    reason: str | None = None  # why something is short
    signature: bytes | None = None
    photos: Sequence[bytes] = ()
    user_id: uuid.UUID | None = None
    wa_message_id: str | None = None


def is_short(note: DeliveryNote) -> bool:
    return any((ln.qty_delivered or ZERO) < ln.qty_ordered for ln in note.lines)


def _apply_quantities(note: DeliveryNote, quantities: dict[uuid.UUID, Decimal] | None) -> None:
    if quantities is not None and set(quantities) - {ln.id for ln in note.lines}:
        raise DocumentError("That line isn't on this delivery note.", 422)
    for ln in note.lines:
        qty = ln.qty_ordered if quantities is None else quantities.get(ln.id, ln.qty_ordered)
        if qty < ZERO or qty > ln.qty_ordered:
            raise DocumentError(
                f"Delivered can't be more than the {format_qty(ln.qty_ordered)} on the note.", 422
            )
        if qty + ln.qty_credited > ln.qty_ordered:
            raise DocumentError("Part of this was already credited, so it can't be changed.")
        ln.qty_delivered = qty


async def _add_files(session: AsyncSession, note: DeliveryNote, proof: Proof) -> None:
    files = [("signature", proof.signature)] if proof.signature else []
    files += [("photo", p) for p in proof.photos]
    if not files:
        return
    count = await session.scalar(
        select(func.count())
        .select_from(DeliveryFile)
        .where(DeliveryFile.delivery_note_id == note.id)
    )
    if (count or 0) + len(files) > MAX_FILES:
        raise DocumentError("This delivery note already has enough photos.")
    source = {"screen": "screen", "photo": "whatsapp", "office": "office"}[proof.captured_by]
    for kind, raw in files:
        data = clean_image(raw)  # raises BadImageError
        session.add(
            DeliveryFile(
                business_id=note.business_id,
                delivery_note_id=note.id,
                kind=kind,
                source=source,
                mime="image/jpeg",
                data=data,
                sha256=hashlib.sha256(data).hexdigest(),
                wa_message_id=proof.wa_message_id,
            )
        )


async def record_delivery(session: AsyncSession, note: DeliveryNote, proof: Proof) -> None:
    """Apply proof to a locked note. The caller commits."""
    if note.status is DeliveryStatus.cancelled:
        raise DocumentError("This delivery note was cancelled.")
    first = note.status in WAITING
    if proof.captured_by == "screen" and not first:
        raise DocumentError("This delivery has already been recorded.")
    await _add_files(session, note, proof)
    if proof.captured_by == "photo" and not first:
        # Already recorded: an extra photo is kept as evidence and changes nothing else.
        _audit(session, note, "photo_added", None)
        return
    _apply_quantities(note, proof.quantities)
    short = is_short(note)
    if note.status is not DeliveryStatus.disputed:
        note.status = DeliveryStatus.partially_delivered if short else DeliveryStatus.delivered
        note.exception_reason = proof.reason if short else None
    if first:
        note.delivered_at = _now()
        note.captured_by = proof.captured_by
    note.needs_check = proof.captured_by == "photo"
    if proof.signed_by:
        note.signed_by_name = proof.signed_by
    if proof.gps:
        note.gps_lat, note.gps_lng = proof.gps
    _audit(
        session,
        note,
        "recorded",
        proof.user_id,
        {"how": proof.captured_by, "status": note.status.value},
    )


async def resolve_dispute(
    session: AsyncSession, ctx: BusinessContext, note_id: uuid.UUID, outcome: str
) -> DeliveryNote:
    """The owner sorted it out with the customer; back to what was actually delivered."""
    note = await get_note(session, ctx.business_id, note_id, lock=True)
    if note.status is not DeliveryStatus.disputed:
        raise DocumentError("This delivery isn't disputed.")
    note.status = DeliveryStatus.partially_delivered if is_short(note) else DeliveryStatus.delivered
    note.needs_check = False
    note.exception_reason = None
    _audit(session, note, "dispute_resolved", ctx.user.id, {"outcome": outcome})
    await session.commit()
    return await get_note(session, ctx.business_id, note_id)


def customer_reply(session: AsyncSession, note: DeliveryNote, *, received: bool) -> bool:
    """The customer tapped Received or Problem. Returns False when it changes nothing."""
    if note.status not in DONE or note.status is DeliveryStatus.disputed:
        return False
    if received:
        if note.customer_confirmed_at:
            return False
        note.customer_confirmed_at = _now()
        note.needs_check = False  # the customer vouches for the quantities
        _audit(session, note, "customer_confirmed", None)
        return True
    note.status = DeliveryStatus.disputed
    note.customer_confirmed_at = None
    note.exception_reason = "The customer reported a problem on WhatsApp"
    _audit(session, note, "customer_problem", None)
    return True


async def save_photo(
    session: AsyncSession, note_id: uuid.UUID, data: bytes, wa_message_id: str
) -> DeliveryNote | None:
    """Attach a photo that came in on WhatsApp. None if it was handled before."""
    business_id = await session.scalar(
        select(DeliveryNote.business_id).where(DeliveryNote.id == note_id)
    )
    seen = await session.scalar(
        select(DeliveryFile.id).where(DeliveryFile.wa_message_id == wa_message_id)
    )
    if business_id is None or seen is not None:
        return None
    note = await get_note(session, business_id, note_id, lock=True)
    await record_delivery(session, note, Proof("photo", photos=[data], wa_message_id=wa_message_id))
    try:
        await session.commit()
    except IntegrityError:  # the same webhook, handled at the same moment
        await session.rollback()
        return None
    return await get_note(session, business_id, note_id)


# --- orders ---------------------------------------------------------------------------


def closure_of(invoice: Invoice, notes: Sequence[DeliveryNote]) -> closure.Closure:
    return closure.evaluate(
        [closure.OrderLine(ln.id, ln.qty) for ln in invoice.lines],
        [
            closure.Note(
                n.status.value,
                n.needs_check,
                [
                    closure.NoteLine(ln.document_line_id, ln.qty_delivered, ln.qty_credited)
                    for ln in n.lines
                ],
            )
            for n in notes
        ],
        settled=invoice.status in (InvoiceStatus.paid, InvoiceStatus.credited),
    )


def draft_credit(invoice: Invoice, shortfall: dict[uuid.UUID, Decimal]) -> list[LineIn]:
    """The credit note for goods that never arrived, at the prices that were invoiced."""
    return [
        LineIn(
            product_id=ln.product_id,
            description=f"Not delivered: {ln.description}"[:2000],
            unit=ln.unit,
            qty=shortfall[ln.id],
            unit_price=ln.unit_price,
            discount_pct=ln.discount_pct,
            vat_applicable=ln.vat_rate > 0,
        )
        for ln in invoice.lines
        if ln.id in shortfall
    ]


def _settle_shortfall(notes: Sequence[DeliveryNote], shortfall: dict[uuid.UUID, Decimal]) -> None:
    """Mark missing goods as credited on the notes they were missing from."""
    left = dict(shortfall)
    for n in notes:
        if n.status is DeliveryStatus.cancelled:
            continue
        for ln in n.lines:
            gap = ln.qty_ordered - (ln.qty_delivered or ZERO) - ln.qty_credited
            take = min(gap, left.get(ln.document_line_id, ZERO))
            if take > ZERO:
                ln.qty_credited += take
                left[ln.document_line_id] -= take
    if any(v > ZERO for v in left.values()):
        raise DocumentError(
            "Some of these goods were never sent out. Make a delivery note for the rest first."
        )


async def credit_shortfall(
    session: AsyncSession, ctx: BusinessContext, invoice_id: uuid.UUID
) -> CreditNote:
    """Issue the drafted credit note and mark the missing goods as settled, together."""
    invoice = await get_invoice(session, ctx, invoice_id, lock=True)
    notes = await notes_for_invoice(session, ctx.business_id, invoice_id)
    shortfall = closure_of(invoice, notes).shortfall
    if not shortfall:
        raise DocumentError("Nothing is short on this order.")
    if invoice.status is InvoiceStatus.paid:
        raise DocumentError(
            "This invoice is already paid, so the customer is owed a refund, not a credit. "
            "Deliver the rest on a new delivery note, or refund them."
        )
    _settle_shortfall(notes, shortfall)
    numbers = ", ".join(n.number for n in notes if n.status in DONE)
    # issue_credit_note commits this and the changes above in one transaction; if it refuses,
    # nothing is saved.
    return await credit_notes.issue_credit_note(
        session,
        ctx,
        invoice_id,
        CreditNoteIn(
            reason=f"Short delivery: {numbers}"[:500], lines=draft_credit(invoice, shortfall)
        ),
    )


# --- lists ----------------------------------------------------------------------------


async def list_notes(
    session: AsyncSession, business_id: uuid.UUID, status: Filter, q: str | None, limit: int
) -> list[DeliveryNote]:
    stmt = query_for(business_id)
    if status == "waiting":
        stmt = stmt.where(DeliveryNote.status.in_(WAITING))
    elif status == "delivered":
        stmt = stmt.where(DeliveryNote.status.in_(DONE))
    elif status == "attention":
        stmt = stmt.where(
            or_(
                DeliveryNote.needs_check.is_(True),
                DeliveryNote.status == DeliveryStatus.disputed,
            )
        )
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = (
            stmt.join(Customer, Customer.id == DeliveryNote.customer_id)
            .join(Invoice, Invoice.id == DeliveryNote.invoice_id)
            .where(
                or_(
                    DeliveryNote.number.ilike(like, escape="\\"),
                    Invoice.number.ilike(like, escape="\\"),
                    Customer.name.ilike(like, escape="\\"),
                )
            )
        )
    stmt = stmt.order_by(DeliveryNote.created_at.desc(), DeliveryNote.number.desc()).limit(limit)
    return list((await session.execute(stmt)).scalars())


async def files_of(session: AsyncSession, note_id: uuid.UUID) -> list[DeliveryFile]:
    return list(
        (
            await session.execute(
                select(DeliveryFile)
                .where(DeliveryFile.delivery_note_id == note_id)
                .order_by(DeliveryFile.created_at)
            )
        ).scalars()
    )


async def file_data(
    session: AsyncSession, business_id: uuid.UUID, note_id: uuid.UUID, file_id: uuid.UUID
) -> tuple[bytes, str]:
    row = (
        await session.execute(
            select(DeliveryFile.data, DeliveryFile.mime).where(
                DeliveryFile.id == file_id,
                DeliveryFile.delivery_note_id == note_id,
                DeliveryFile.business_id == business_id,
            )
        )
    ).first()
    if row is None:
        raise NotFoundError
    return row[0], row[1]
