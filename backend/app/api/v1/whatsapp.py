import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response

from app.core.config import get_settings
from app.core.deps import CurrentBusiness, SessionDep
from app.integrations import whatsapp as wa
from app.models import InvoiceStatus, QuoteStatus, WhatsAppMessage
from app.schemas.whatsapp import (
    ConversationOut,
    MessageOut,
    ReplyIn,
    SendIn,
    ShareLinkOut,
    TemplateOut,
    ThreadOut,
    WhatsAppStatusOut,
)
from app.services import documents as docs
from app.services import plans, share_links
from app.services import whatsapp as svc

router = APIRouter(prefix="/whatsapp", tags=["whatsapp"])
DispatcherDep = Annotated[svc.Dispatcher, Depends(svc.get_dispatcher)]

# Inline only for types a browser can't run script from; anything else downloads.
_INLINE = {"image/jpeg", "image/png", "image/webp", "application/pdf"}


def _err(exc: svc.WhatsAppSendError) -> HTTPException:
    return HTTPException(exc.status_code, exc.message)


@router.get("/status", response_model=WhatsAppStatusOut)
async def status(ctx: CurrentBusiness, session: SessionDep) -> WhatsAppStatusOut:
    s = get_settings()
    return WhatsAppStatusOut(
        enabled=s.whatsapp_enabled,
        can_send=s.whatsapp_enabled and plans.effective_plan(ctx.business).whatsapp != 0,
        display_number=s.whatsapp_display_number or None,
        templates=[
            TemplateOut(
                name=t.name,
                category=t.category,
                body=t.body,
                header_document=t.header_document,
                button=t.button,
            )
            for t in svc.TEMPLATES.values()
        ],
        unread=await svc.unread_total(session, ctx.business_id),
    )


@router.get("/conversations", response_model=list[ConversationOut])
async def conversations(
    ctx: CurrentBusiness, session: SessionDep, q: str | None = None
) -> list[ConversationOut]:
    return [
        ConversationOut(
            customer_id=c.customer.id,
            name=c.customer.name,
            phone=c.customer.phone_whatsapp,
            opt_in=c.customer.whatsapp_opt_in,
            last=MessageOut.model_validate(c.last),
            unread=c.unread,
            window_open_until=c.window_until,
        )
        for c in await svc.conversations(session, ctx.business_id, q)
    ]


@router.get("/conversations/{customer_id}", response_model=ThreadOut)
async def thread(customer_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> ThreadOut:
    try:
        customer = await svc.load_customer(session, ctx.business_id, customer_id)
    except svc.WhatsAppSendError as exc:
        raise _err(exc) from None
    messages = await svc.thread(session, ctx.business_id, customer_id)
    last_in = max((m.created_at for m in messages if m.direction.value == "inbound"), default=None)
    return ThreadOut(
        customer_id=customer.id,
        name=customer.name,
        phone=customer.phone_whatsapp,
        opt_in=customer.whatsapp_opt_in,
        window_open_until=svc.window_open_until(last_in),
        messages=[MessageOut.model_validate(m) for m in messages],
    )


@router.post("/conversations/{customer_id}/seen", status_code=204)
async def seen(customer_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> None:
    await svc.mark_seen(session, ctx.business_id, customer_id)


@router.post("/conversations/{customer_id}/messages", response_model=MessageOut, status_code=201)
async def reply(
    customer_id: uuid.UUID,
    data: ReplyIn,
    ctx: CurrentBusiness,
    session: SessionDep,
    dispatch: DispatcherDep,
) -> MessageOut:
    try:
        customer = await svc.load_customer(session, ctx.business_id, customer_id)
        msg = await svc.queue_reply(session, ctx.business, customer, data.body, ctx.user.id)
    except svc.WhatsAppSendError as exc:
        raise _err(exc) from None
    await dispatch(msg.id)
    return MessageOut.model_validate(msg)


@router.post("/send", response_model=MessageOut, status_code=201)
async def send(
    data: SendIn, ctx: CurrentBusiness, session: SessionDep, dispatch: DispatcherDep
) -> MessageOut:
    """Send a document on WhatsApp. A draft invoice or quote is numbered (marked sent) first."""
    biz, uid = ctx.business, ctx.user.id
    try:
        if data.kind == "invoice":
            try:
                inv = await docs.get_invoice(session, ctx, data.id)
                if inv.status is InvoiceStatus.draft:
                    svc.require_enabled()  # don't number it if we can't send it
                    await svc.check_recipient(session, biz.id, inv.customer)
                    inv = await docs.send_invoice(session, ctx, data.id)
            except docs.NotFoundError:
                raise HTTPException(404, "Invoice not found") from None
            except docs.DocumentError as exc:
                raise HTTPException(exc.status_code, exc.message) from None
            msg = await svc.queue_invoice(session, biz, inv, uid)
        elif data.kind == "quote":
            try:
                quote = await docs.get_quote(session, ctx, data.id)
                if quote.status is QuoteStatus.draft:
                    svc.require_enabled()
                    await svc.check_recipient(session, biz.id, quote.customer)
                    quote = await docs.send_quote(session, ctx, data.id)
            except docs.NotFoundError:
                raise HTTPException(404, "Quote not found") from None
            except docs.DocumentError as exc:
                raise HTTPException(exc.status_code, exc.message) from None
            msg = await svc.queue_quote(session, biz, quote, uid)
        elif data.kind == "statement":
            if data.start and data.end and data.start > data.end:
                raise HTTPException(422, "The start date must be before the end date")
            customer = await svc.load_customer(session, biz.id, data.id)
            msg = await svc.queue_statement(session, biz, customer, uid, data.start, data.end)
        elif data.kind == "reminder":
            reminder = await svc.load_reminder(session, biz.id, data.id)
            msg = await svc.queue_reminder(session, biz, reminder, uid)
        else:
            payment = await svc.load_payment(session, biz.id, data.id)
            msg = await svc.queue_receipt(session, biz, payment, uid)
    except svc.WhatsAppSendError as exc:
        raise _err(exc) from None
    await dispatch(msg.id)
    return MessageOut.model_validate(msg)


@router.get("/share/{kind}/{object_id}", response_model=ShareLinkOut)
async def share_link(
    kind: Literal["invoice", "quote", "statement"],
    object_id: uuid.UUID,
    ctx: CurrentBusiness,
    session: SessionDep,
) -> ShareLinkOut:
    """The customer-facing link to a sent document (for click-to-chat without the API)."""
    try:
        if kind == "invoice":
            inv = await docs.get_invoice(session, ctx, object_id)
            if inv.status is InvoiceStatus.draft:
                raise HTTPException(409, "Send the invoice first: drafts can't be shared.")
        elif kind == "quote":
            quote = await docs.get_quote(session, ctx, object_id)
            if quote.status is QuoteStatus.draft:
                raise HTTPException(409, "Send the quote first: drafts can't be shared.")
        else:
            await svc.load_customer(session, ctx.business_id, object_id)
    except docs.NotFoundError:
        raise HTTPException(404, f"{kind.capitalize()} not found") from None
    except svc.WhatsAppSendError as exc:
        raise _err(exc) from None
    return ShareLinkOut(url=share_links.share_url(kind, object_id))


@router.get("/messages", response_model=list[MessageOut])
async def document_messages(
    doc_type: Literal["invoice", "quote", "statement"],
    doc_id: uuid.UUID,
    ctx: CurrentBusiness,
    session: SessionDep,
) -> list[MessageOut]:
    rows = await svc.for_document(session, ctx.business_id, doc_type, doc_id)
    return [MessageOut.model_validate(m) for m in rows]


@router.get("/messages/{message_id}", response_model=MessageOut)
async def get_message(
    message_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep
) -> MessageOut:
    try:
        return MessageOut.model_validate(
            await svc.get_message(session, ctx.business_id, message_id)
        )
    except svc.WhatsAppSendError as exc:
        raise _err(exc) from None


@router.get("/messages/{message_id}/media")
async def media(message_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> Response:
    """A photo or file the customer sent, fetched from WhatsApp on demand."""
    try:
        msg: WhatsAppMessage = await svc.get_message(session, ctx.business_id, message_id)
    except svc.WhatsAppSendError as exc:
        raise _err(exc) from None
    if not msg.media_id:
        raise HTTPException(404, "This message has no attachment")
    try:
        content, mime = await wa.download_media(msg.media_id)
    except wa.WhatsAppError as exc:
        raise HTTPException(502, exc.message) from None
    mime = mime.split(";")[0].strip().lower()
    disposition = "inline" if mime in _INLINE else "attachment"
    name = "".join(ch for ch in (msg.media_filename or f"whatsapp-{msg.id}") if ch.isprintable())
    safe = name.replace('"', "").replace("\\", "")[:120]
    return Response(
        content,
        media_type=mime if mime in _INLINE else "application/octet-stream",
        headers={
            "Content-Disposition": f'{disposition}; filename="{safe}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
            "Cache-Control": "private, max-age=3600",
        },
    )
