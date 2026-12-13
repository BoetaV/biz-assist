"""Delivery notes, orders and the "Needs attention" queue (milestones 13 and 14)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import ValidationError

from app.api.v1._documents import errors, pdf_response
from app.core.deps import BusinessAdmin, CurrentBusiness, SessionDep
from app.models import DeliveryNote, Invoice
from app.schemas.delivery import (
    AttentionItem,
    CreateNoteIn,
    DeliveryFileOut,
    NoteLineOut,
    NoteListItem,
    NoteOut,
    OrderOut,
    PublicDelivery,
    PublicLine,
    RecordIn,
    ResolveIn,
    ShortLine,
    SignIn,
)
from app.schemas.document import CreditNoteOut
from app.schemas.whatsapp import MessageOut
from app.services import attention, rendering
from app.services import deliveries as svc
from app.services import documents as docs
from app.services import whatsapp as wa_svc
from app.services.credit_notes import credit_note_out
from app.services.delivery_qr import BadImageError, delivery_url
from app.services.totals import LineInput, calculate

router = APIRouter(tags=["deliveries"])
DispatcherDep = Annotated[wa_svc.Dispatcher, Depends(wa_svc.get_dispatcher)]

NOUN = "Delivery note"
MAX_UPLOAD = 10 * 1024 * 1024
MAX_PHOTOS = 4


def _item(n: DeliveryNote) -> NoteListItem:
    return NoteListItem(
        id=n.id,
        number=n.number,
        status=n.status,
        needs_check=n.needs_check,
        invoice_id=n.invoice_id,
        invoice_number=n.invoice.number or "",
        customer_id=n.customer_id,
        customer_name=n.customer.name,
        issue_date=n.issue_date,
        delivered_at=n.delivered_at,
        customer_confirmed_at=n.customer_confirmed_at,
    )


async def _out(session: SessionDep, n: DeliveryNote) -> NoteOut:
    return NoteOut(
        **_item(n).model_dump(),
        customer_phone=n.customer.phone_whatsapp,
        deliver_to=n.deliver_to,
        instructions=n.instructions,
        signed_by_name=n.signed_by_name,
        captured_by=n.captured_by,
        gps_lat=n.gps_lat,
        gps_lng=n.gps_lng,
        exception_reason=n.exception_reason,
        lines=[
            NoteLineOut(
                id=ln.id,
                document_line_id=ln.document_line_id,
                description=ln.description,
                unit=ln.unit,
                qty_ordered=ln.qty_ordered,
                qty_delivered=ln.qty_delivered,
                qty_credited=ln.qty_credited,
            )
            for ln in n.lines
        ],
        files=[
            DeliveryFileOut(id=f.id, kind=f.kind, source=f.source, created_at=f.created_at)
            for f in await svc.files_of(session, n.id)
        ],
        delivery_url=delivery_url(n.id),
    )


async def _read(file: UploadFile) -> bytes:
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "Photos can be up to 10 MB each.")
    return data


# --- orders (from the invoice) ---------------------------------------------------------


def _order(invoice: Invoice, notes: list[DeliveryNote]) -> OrderOut:
    result = svc.closure_of(invoice, notes)
    left = svc.remaining(invoice, notes)
    total = None
    if result.shortfall:
        total = calculate(
            [
                LineInput(result.shortfall[ln.id], ln.unit_price, ln.discount_pct, ln.vat_rate)
                for ln in invoice.lines
                if ln.id in result.shortfall
            ]
        ).total
    return OrderOut(
        state=result.state,
        delivery=result.delivery,
        settled=result.settled,
        notes=[_item(n) for n in notes],
        remaining=[
            ShortLine(document_line_id=ln.id, description=ln.description, qty=left[ln.id])
            for ln in invoice.lines
            if left[ln.id] > 0
        ],
        shortfall=[
            ShortLine(
                document_line_id=ln.id, description=ln.description, qty=result.shortfall[ln.id]
            )
            for ln in invoice.lines
            if ln.id in result.shortfall
        ],
        credit_total=total,
    )


@router.get("/invoices/{invoice_id}/order", response_model=OrderOut)
async def order(invoice_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> OrderOut:
    async with errors("Invoice"):
        invoice = await docs.get_invoice(session, ctx, invoice_id)
        return _order(invoice, await svc.notes_for_invoice(session, ctx.business_id, invoice_id))


@router.post("/invoices/{invoice_id}/delivery-notes", response_model=NoteOut, status_code=201)
async def create(
    invoice_id: uuid.UUID, data: CreateNoteIn, ctx: CurrentBusiness, session: SessionDep
) -> NoteOut:
    async with errors("Invoice"):
        wanted = (
            {ln.document_line_id: ln.qty for ln in data.lines} if data.lines is not None else None
        )
        note = await svc.create_note(
            session, ctx, invoice_id, wanted, data.deliver_to, data.instructions
        )
        return await _out(session, note)


@router.post(
    "/invoices/{invoice_id}/order/credit-shortfall", response_model=CreditNoteOut, status_code=201
)
async def credit_shortfall(
    invoice_id: uuid.UUID, ctx: BusinessAdmin, session: SessionDep
) -> CreditNoteOut:
    """Issue the drafted credit note for goods that weren't delivered. Owner/admin only."""
    async with errors("Invoice"):
        return credit_note_out(await svc.credit_shortfall(session, ctx, invoice_id))


@router.get("/attention", response_model=list[AttentionItem])
async def attention_queue(ctx: CurrentBusiness, session: SessionDep) -> list[AttentionItem]:
    return [
        AttentionItem(
            kind=i.kind,
            title=i.title,
            detail=i.detail,
            href=i.href,
            invoice_id=i.invoice_id,
            delivery_note_id=i.delivery_note_id,
            amount=i.amount,
            at=i.at,
        )
        for i in await attention.queue(session, ctx.business_id)
    ]


# --- delivery notes ---------------------------------------------------------------------


@router.get("/delivery-notes", response_model=list[NoteListItem])
async def list_notes(
    ctx: CurrentBusiness,
    session: SessionDep,
    status: Annotated[svc.Filter, Query()] = "all",
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[NoteListItem]:
    return [_item(n) for n in await svc.list_notes(session, ctx.business_id, status, q, limit)]


@router.get("/delivery-notes/{note_id}", response_model=NoteOut)
async def get(note_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> NoteOut:
    async with errors(NOUN):
        return await _out(session, await svc.get_note(session, ctx.business_id, note_id))


@router.get("/delivery-notes/{note_id}/pdf")
async def pdf(
    note_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep, download: bool = False
) -> Response:
    async with errors(NOUN):
        note = await svc.get_note(session, ctx.business_id, note_id)
        body = await rendering.render_delivery_pdf(ctx.business, note)
        return pdf_response(body, f"{note.number}.pdf", download=download)


@router.get("/delivery-notes/{note_id}/files/{file_id}")
async def file(
    note_id: uuid.UUID, file_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep
) -> Response:
    async with errors("Photo"):
        data, mime = await svc.file_data(session, ctx.business_id, note_id, file_id)
        return Response(
            data,
            media_type=mime,
            headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
        )


@router.post("/delivery-notes/{note_id}/dispatch", response_model=NoteOut)
async def dispatch(note_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> NoteOut:
    async with errors(NOUN):
        return await _out(session, await svc.set_out_for_delivery(session, ctx, note_id))


@router.post("/delivery-notes/{note_id}/cancel", response_model=NoteOut)
async def cancel(note_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> NoteOut:
    async with errors(NOUN):
        return await _out(session, await svc.cancel_note(session, ctx, note_id))


@router.post("/delivery-notes/{note_id}/record", response_model=NoteOut)
async def record(
    note_id: uuid.UUID, data: RecordIn, ctx: CurrentBusiness, session: SessionDep
) -> NoteOut:
    """Record a delivery in the office, or confirm the quantities on a photographed note."""
    async with errors(NOUN):
        note = await svc.get_note(session, ctx.business_id, note_id, lock=True)
        await svc.record_delivery(
            session,
            note,
            svc.Proof(
                "office",
                quantities={ln.id: ln.qty for ln in data.lines},
                signed_by=data.signed_by,
                reason=data.reason,
                user_id=ctx.user.id,
            ),
        )
        await session.commit()
        return await _out(session, await svc.get_note(session, ctx.business_id, note_id))


@router.post("/delivery-notes/{note_id}/resolve", response_model=NoteOut)
async def resolve(
    note_id: uuid.UUID, data: ResolveIn, ctx: CurrentBusiness, session: SessionDep
) -> NoteOut:
    async with errors(NOUN):
        return await _out(session, await svc.resolve_dispute(session, ctx, note_id, data.outcome))


@router.post("/delivery-notes/{note_id}/send", response_model=MessageOut, status_code=201)
async def send(
    note_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep, dispatcher: DispatcherDep
) -> MessageOut:
    """WhatsApp the delivery note to the customer, so they know what's coming."""
    async with errors(NOUN):
        note = await svc.get_note(session, ctx.business_id, note_id)
        try:
            msg = await wa_svc.queue_delivery_note(session, ctx.business, note, ctx.user.id)
        except wa_svc.WhatsAppSendError as exc:
            raise HTTPException(exc.status_code, exc.message) from None
        await dispatcher(msg.id)
        return MessageOut.model_validate(msg)


# --- public: whoever has the note scans the code and signs ------------------------------


@router.get("/public/deliveries/{token}", response_model=PublicDelivery)
async def public_note(token: str, session: SessionDep, response: Response) -> PublicDelivery:
    response.headers["X-Robots-Tag"] = "noindex"
    async with errors("This delivery note"):
        business, note = await svc.note_by_token(session, token)
        return PublicDelivery(
            business_name=business.trading_name or business.name,
            logo_url=business.logo_url,
            brand_color=business.brand_color,
            number=note.number,
            customer_name=note.customer.name,
            # Once it's delivered the link shows only that: no need for the address any more.
            deliver_to=note.deliver_to if note.status in svc.WAITING else None,
            instructions=note.instructions if note.status in svc.WAITING else None,
            can_sign=note.status in svc.WAITING,
            status=note.status,
            delivered_at=note.delivered_at,
            lines=[
                PublicLine(
                    id=ln.id,
                    description=ln.description,
                    unit=ln.unit,
                    qty_ordered=ln.qty_ordered,
                    qty_delivered=ln.qty_delivered,
                )
                for ln in note.lines
            ],
        )


@router.post("/public/deliveries/{token}/sign", status_code=204)
async def public_sign(
    token: str,
    session: SessionDep,
    dispatcher: DispatcherDep,
    data: Annotated[str, Form(max_length=40_000)],
    signature: Annotated[UploadFile, File()],
    photos: Annotated[list[UploadFile] | None, File()] = None,
) -> None:
    """`data` is SignIn as JSON; the signature and photos are images."""
    try:
        body = SignIn.model_validate_json(data)
    except ValidationError as exc:
        raise HTTPException(422, exc.errors()[0]["msg"]) from None
    if photos and len(photos) > MAX_PHOTOS:
        raise HTTPException(422, f"Add up to {MAX_PHOTOS} photos.")
    async with errors("This delivery note"):
        _, note = await svc.note_by_token(session, token, lock=True)
        try:
            await svc.record_delivery(
                session,
                note,
                svc.Proof(
                    "screen",
                    quantities={ln.id: ln.qty for ln in body.lines},
                    signed_by=body.signed_by,
                    gps=(body.lat, body.lng)
                    if body.lat is not None and body.lng is not None
                    else None,
                    reason=body.reason,
                    signature=await _read(signature),
                    photos=[await _read(p) for p in photos or []],
                ),
            )
        except BadImageError as exc:
            raise HTTPException(422, str(exc)) from None
        await session.commit()
        message_id = await wa_svc.ask_customer_to_confirm(session, note.business_id, note.id)
        if message_id:
            await dispatcher(message_id)
