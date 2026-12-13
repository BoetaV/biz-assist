"""WhatsApp: what we send, to whom, when it's allowed, and what comes back.

Rules (Meta policy + POPIA, CLAUDE.md §5 and §8):
- Business-initiated messages must be approved templates, and only go to customers who have
  agreed to WhatsApp messages (opt-in recorded on the customer).
- Within 24 hours of the customer's last message ("customer-service window") we may reply
  freely: plain text, or a PDF with a caption. That needs no template and no opt-in, because
  the customer started the conversation.
- A customer who replies STOP is opted out; START opts them back in. Both are audited.

Sending is asynchronous: the API stores a `queued` message and hands its id to the ARQ worker
(`deliver`), which renders the PDF, uploads it to WhatsApp and sends. Delivery and read
receipts arrive later through the webhook.
"""

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.integrations import whatsapp as wa
from app.models import (
    Business,
    Customer,
    DeliveryNote,
    Invoice,
    InvoiceStatus,
    Membership,
    MembershipRole,
    MonthlyReport,
    Payment,
    Quote,
    QuoteStatus,
    Refund,
    RefundKind,
    Reminder,
    ReminderChannel,
    ReminderStatus,
    User,
    WaDirection,
    WaKind,
    WaStatus,
    WhatsAppMessage,
)
from app.models.whatsapp import STATUS_RANK
from app.services import audit, deliveries, payments, plans, rendering, share_links
from app.services.debtors import default_period, statement_for
from app.services.delivery_qr import BadImageError, find_note_id, make_token, parse_token
from app.services.documents import (
    DocumentError,
    NotFoundError,
    invoice_query_for,
    quote_query_for,
    today_sa,
)
from app.services.formatting import format_date, format_zar
from app.services.parsing import normalize_phone

log = logging.getLogger(__name__)

WINDOW = timedelta(hours=24)
MAX_TRIES = 4
_OPEN = (InvoiceStatus.sent, InvoiceStatus.partially_paid)
_STOP_WORDS = {"STOP", "STOP ALL", "UNSUBSCRIBE", "OPT OUT", "OPT-OUT"}
_START_WORDS = {"START", "SUBSCRIBE", "OPT IN", "OPT-IN"}


# --- templates ------------------------------------------------------------------------


@dataclass(frozen=True)
class Template:
    name: str
    body: str  # exactly as submitted to Meta; {{n}} are the parameters
    header_document: bool
    button: str | None  # label of the URL button whose suffix is the share token
    quick_replies: tuple[str, ...] = ()
    category: str = "UTILITY"

    def render(self, params: list[str]) -> str:
        text = self.body
        for i, p in enumerate(params, start=1):
            text = text.replace(f"{{{{{i}}}}}", wa.clean_param(p))
        return text


TEMPLATES: dict[str, Template] = {
    t.name: t
    for t in (
        Template(
            "invoice_sent",
            "Hi {{1}}, {{2}} has sent you invoice {{3}} for {{4}}, due on {{5}}. "
            "The PDF is attached, and you can also view it online.",
            header_document=True,
            button="View and pay",
        ),
        Template(
            "quote_sent",
            "Hi {{1}}, {{2}} has sent you quote {{3}} for {{4}}, valid until {{5}}. "
            "The PDF is attached, and you can also view it online.",
            header_document=True,
            button="View quote",
        ),
        Template(
            "payment_reminder",
            "Hi {{1}}, this is a reminder from {{2}} that invoice {{3}} for {{4}} {{5}}. "
            "If you've already paid, thank you, and please ignore this message.",
            header_document=True,
            button="View and pay",
        ),
        Template(
            "payment_received",
            "Hi {{1}}, thank you! {{2}} has received your payment of {{3}} for invoice {{4}}. "
            "Balance still owing: {{5}}. We appreciate your business.",
            header_document=False,
            button=None,
        ),
        Template(
            "statement_sent",
            "Hi {{1}}, here is your statement from {{2}} up to {{3}}. Balance owing: {{4}}. "
            "Reply here if you have any questions.",
            header_document=True,
            button="View statement",
        ),
        Template(
            "refund_processed",
            "Hi {{1}}, {{2}} has refunded {{3}} for invoice {{4}}. It can take a few working "
            "days to show in your account.",
            header_document=False,
            button=None,
        ),
        Template(
            "delivery_note_sent",
            "Hi {{1}}, your delivery from {{2}} is on its way. Delivery note {{3}} for invoice "
            "{{4}} is attached. Please check the goods when they arrive.",
            header_document=True,
            button=None,
        ),
        Template(
            "delivery_confirmation",
            "Hi {{1}}, {{2}} has marked delivery {{3}} (invoice {{4}}) as delivered. Did you "
            "receive everything in good order?",
            header_document=False,
            button=None,
            quick_replies=("Received", "Problem"),
        ),
        Template(
            "monthly_report",
            "Hi {{1}}, your Biz-Assist report for {{2}} ({{3}}) is ready. Revenue: {{4}}. "
            "Cash collected: {{5}}. Outstanding: {{6}}. The full report is attached.",
            header_document=True,
            button=None,
        ),
    )
}


class WhatsAppSendError(Exception):
    def __init__(self, message: str, status_code: int = 409) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class TransientSendError(Exception):
    """Delivery failed in a way worth retrying; the message stays queued."""


# --- helpers --------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(dt: datetime) -> datetime:
    # SQLite (tests) hands back naive datetimes; Postgres returns aware ones.
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def first_name(customer: Customer) -> str:
    return (customer.contact_person or customer.name).split()[0]


def _biz_name(business: Business) -> str:
    return business.trading_name or business.name


def _money(value: Decimal) -> str:
    return format_zar(value).replace(chr(0xA0), " ")


async def last_inbound_at(
    session: AsyncSession, business_id: uuid.UUID, customer_id: uuid.UUID
) -> datetime | None:
    at = (
        await session.execute(
            select(func.max(WhatsAppMessage.created_at)).where(
                WhatsAppMessage.business_id == business_id,
                WhatsAppMessage.customer_id == customer_id,
                WhatsAppMessage.direction == WaDirection.inbound,
            )
        )
    ).scalar_one_or_none()
    return _aware(at) if at else None


def window_open_until(
    last_inbound: datetime | None, now: datetime | None = None
) -> datetime | None:
    """When the free-reply window closes, or None if it's closed."""
    if last_inbound is None:
        return None
    until = _aware(last_inbound) + WINDOW
    return until if until > (now or _now()) else None


def require_enabled() -> None:
    if not get_settings().whatsapp_enabled:
        raise WhatsAppSendError("WhatsApp isn't set up on this server yet.", 503)


def check_not_opted_out(customer: Customer) -> None:
    """POPIA: after STOP, nothing goes out (even inside the 24-hour window) until START."""
    if customer.whatsapp_opted_out_at is not None:
        raise WhatsAppSendError(
            f"{customer.name} replied STOP, so they won't get WhatsApp messages from you. They "
            "can reply START to opt back in, or you can record their renewed agreement on the "
            "customer."
        )


async def check_recipient(
    session: AsyncSession, business_id: uuid.UUID, customer: Customer
) -> tuple[str, bool]:
    """(phone, window_open) for a customer, or a clear error if we may not message them."""
    require_enabled()
    if not customer.phone_whatsapp:
        raise WhatsAppSendError(f"Add a WhatsApp number for {customer.name} first.", 422)
    check_not_opted_out(customer)
    window = window_open_until(await last_inbound_at(session, business_id, customer.id))
    if window is None and not customer.whatsapp_opt_in:
        raise WhatsAppSendError(
            f"{customer.name} hasn't agreed to WhatsApp messages. Record their agreement on "
            "the customer first (POPIA), or wait for them to message you."
        )
    return customer.phone_whatsapp, window is not None


def _message(
    business_id: uuid.UUID,
    customer: Customer | None,
    phone: str,
    user_id: uuid.UUID | None,
    *,
    window: bool,
    template: Template | None,
    params: list[str],
    doc_type: str | None,
    doc_id: uuid.UUID | None,
    doc_label: str | None,
    share: str | None = None,
    text: str | None = None,
    attach_pdf: bool = True,
    extra: dict[str, Any] | None = None,
) -> WhatsAppMessage:
    """Build the outbound row. Inside the window: free text or PDF + caption; else template."""
    url = f"{get_settings().frontend_url.rstrip('/')}/d/{share}" if share else None
    if window:
        body = text or (template.render(params) if template else "")
        if url:
            body += f"\n\nView online: {url}"
        kind = WaKind.document if (attach_pdf and doc_type) else WaKind.text
        template_name = None
    else:
        if template is None:
            raise WhatsAppSendError("This can only be sent within 24 hours of their last message.")
        body = template.render(params)
        kind, template_name = WaKind.template, template.name
    return WhatsAppMessage(
        business_id=business_id,
        customer_id=customer.id if customer else None,
        direction=WaDirection.outbound,
        kind=kind,
        status=WaStatus.queued,
        phone=phone,
        body=body,
        template_name=template_name,
        params={"body": params, "button": share, **(extra or {})},
        doc_type=doc_type,
        doc_id=doc_id,
        doc_label=doc_label,
        created_by=user_id,
    )


async def _save(
    session: AsyncSession, msg: WhatsAppMessage, user_id: uuid.UUID | None
) -> WhatsAppMessage:
    if msg.customer_id is not None:  # the owner's own report messages aren't metered
        business = await session.get(Business, msg.business_id)
        if business is not None:
            await plans.check_quota(session, business, "whatsapp")
    session.add(msg)
    await session.flush()
    audit.record(
        session,
        action="whatsapp.queued",
        entity_type=msg.doc_type or "whatsapp_message",
        entity_id=msg.doc_id or msg.id,
        business_id=msg.business_id,
        user_id=user_id,
        data={"message_id": str(msg.id), "template": msg.template_name, "kind": msg.kind.value},
    )
    await session.commit()
    await session.refresh(msg)
    return msg


# --- queueing (one function per thing we send) ----------------------------------------


async def queue_invoice(
    session: AsyncSession, business: Business, invoice: Invoice, user_id: uuid.UUID | None
) -> WhatsAppMessage:
    if invoice.status in (InvoiceStatus.draft, InvoiceStatus.void) or not invoice.number:
        raise WhatsAppSendError("Only sent invoices can be shared.")
    phone, window = await check_recipient(session, business.id, invoice.customer)
    params = [
        first_name(invoice.customer),
        _biz_name(business),
        invoice.number,
        _money(invoice.total),
        format_date(invoice.due_date),
    ]
    msg = _message(
        business.id,
        invoice.customer,
        phone,
        user_id,
        window=window,
        template=TEMPLATES["invoice_sent"],
        params=params,
        doc_type="invoice",
        doc_id=invoice.id,
        doc_label=invoice.number,
        share=share_links.make_token("invoice", invoice.id),
    )
    return await _save(session, msg, user_id)


async def queue_delivery_note(
    session: AsyncSession, business: Business, note: DeliveryNote, user_id: uuid.UUID | None
) -> WhatsAppMessage:
    if note.status not in deliveries.WAITING:
        raise WhatsAppSendError("This delivery has already been made or cancelled.")
    phone, window = await check_recipient(session, business.id, note.customer)
    params = [
        first_name(note.customer),
        _biz_name(business),
        note.number,
        note.invoice.number or "",
    ]
    msg = _message(
        business.id,
        note.customer,
        phone,
        user_id,
        window=window,
        template=TEMPLATES["delivery_note_sent"],
        params=params,
        doc_type="delivery_note",
        doc_id=note.id,
        doc_label=note.number,
    )
    return await _save(session, msg, user_id)


async def queue_refund_notice(session: AsyncSession, refund: Refund) -> uuid.UUID | None:
    """Tell the customer their refund is on its way. None when we may not message them."""
    if refund.kind is not RefundKind.refund or not get_settings().whatsapp_enabled:
        return None
    business = await session.get(Business, refund.business_id)
    invoice = (
        await session.execute(
            invoice_query_for(refund.business_id).where(Invoice.id == refund.invoice_id)
        )
    ).scalar_one()
    if business is None:
        return None
    try:
        phone, window = await check_recipient(session, business.id, invoice.customer)
        msg = _message(
            business.id,
            invoice.customer,
            phone,
            None,
            window=window,
            template=TEMPLATES["refund_processed"],
            params=[
                first_name(invoice.customer),
                _biz_name(business),
                _money(refund.amount),
                invoice.number or "",
            ],
            doc_type="refund",
            doc_id=invoice.id,
            doc_label=invoice.number,
            attach_pdf=False,
        )
        return (await _save(session, msg, None)).id
    except (WhatsAppSendError, plans.PlanLimitError) as exc:
        log.info("Refund notice not sent: %s", type(exc).__name__)
        return None


async def ask_customer_to_confirm(
    session: AsyncSession, business_id: uuid.UUID, note_id: uuid.UUID
) -> uuid.UUID | None:
    """Ask once whether everything arrived. Quietly does nothing when we may not message them:
    the delivery itself is already recorded and must not fail because of this."""
    business = await session.get(Business, business_id)
    note = await deliveries.get_note(session, business_id, note_id)
    asked = await session.scalar(
        select(WhatsAppMessage.id)
        .where(
            WhatsAppMessage.business_id == business_id,
            WhatsAppMessage.doc_type == "delivery_confirmation",
            WhatsAppMessage.doc_id == note.id,
        )
        .limit(1)
    )
    if business is None or asked is not None or note.status not in deliveries.DONE:
        return None
    try:
        phone, _ = await check_recipient(session, business_id, note.customer)
        # Always the template, even inside the 24-hour window: it has the two buttons.
        msg = _message(
            business_id,
            note.customer,
            phone,
            None,
            window=False,
            template=TEMPLATES["delivery_confirmation"],
            params=[
                first_name(note.customer),
                _biz_name(business),
                note.number,
                note.invoice.number or "",
            ],
            doc_type="delivery_confirmation",
            doc_id=note.id,
            doc_label=note.number,
            extra={"quick_replies": [f"dn:{w}:{make_token(note.id)}" for w in ("ok", "problem")]},
        )
        return (await _save(session, msg, None)).id
    except (WhatsAppSendError, plans.PlanLimitError) as exc:
        log.info("Delivery confirmation for %s not sent: %s", note.id, type(exc).__name__)
        return None


async def queue_quote(
    session: AsyncSession, business: Business, quote: Quote, user_id: uuid.UUID | None
) -> WhatsAppMessage:
    if quote.status is QuoteStatus.draft or not quote.number:
        raise WhatsAppSendError("Only sent quotes can be shared.")
    phone, window = await check_recipient(session, business.id, quote.customer)
    params = [
        first_name(quote.customer),
        _biz_name(business),
        quote.number,
        _money(quote.total),
        format_date(quote.valid_until),
    ]
    msg = _message(
        business.id,
        quote.customer,
        phone,
        user_id,
        window=window,
        template=TEMPLATES["quote_sent"],
        params=params,
        doc_type="quote",
        doc_id=quote.id,
        doc_label=quote.number,
        share=share_links.make_token("quote", quote.id),
    )
    return await _save(session, msg, user_id)


async def queue_statement(
    session: AsyncSession,
    business: Business,
    customer: Customer,
    user_id: uuid.UUID | None,
    start: date | None = None,
    end: date | None = None,
) -> WhatsAppMessage:
    d_start, d_end = default_period(today_sa())
    start, end = start or d_start, end or d_end
    phone, window = await check_recipient(session, business.id, customer)
    st = await statement_for(session, business.id, customer, start, end)
    params = [
        first_name(customer),
        _biz_name(business),
        format_date(end),
        _money(st.closing_balance),
    ]
    msg = _message(
        business.id,
        customer,
        phone,
        user_id,
        window=window,
        template=TEMPLATES["statement_sent"],
        params=params,
        doc_type="statement",
        doc_id=customer.id,
        doc_label="Statement",
        share=share_links.make_token("statement", customer.id),
        extra={"start": start.isoformat(), "end": end.isoformat()},
    )
    return await _save(session, msg, user_id)


def due_phrase(invoice: Invoice, today: date) -> str:
    if invoice.due_date < today:
        return f"was due on {format_date(invoice.due_date)}"
    if invoice.due_date == today:
        return "is due today"
    return f"is due on {format_date(invoice.due_date)}"


async def queue_reminder(
    session: AsyncSession, business: Business, reminder: Reminder, user_id: uuid.UUID | None
) -> WhatsAppMessage:
    invoice = (
        await session.execute(
            invoice_query_for(business.id).where(Invoice.id == reminder.invoice_id)
        )
    ).scalar_one()
    if invoice.status not in _OPEN or invoice.balance <= 0:
        raise WhatsAppSendError("This invoice is no longer owed, so there's nothing to chase.")
    if reminder.status is ReminderStatus.sent:
        raise WhatsAppSendError("This reminder has already been sent.")
    phone, window = await check_recipient(session, business.id, invoice.customer)
    params = [
        first_name(invoice.customer),
        _biz_name(business),
        invoice.number or "",
        _money(invoice.balance),
        due_phrase(invoice, today_sa()),
    ]
    msg = _message(
        business.id,
        invoice.customer,
        phone,
        user_id,
        window=window,
        template=TEMPLATES["payment_reminder"],
        params=params,
        doc_type="reminder",
        doc_id=invoice.id,
        doc_label=invoice.number,
        share=share_links.make_token("invoice", invoice.id),
        # Inside the window the customer gets the reminder exactly as the owner reviewed it.
        text=reminder.message,
        extra={"reminder_id": str(reminder.id)},
    )
    return await _save(session, msg, user_id)


async def queue_receipt(
    session: AsyncSession, business: Business, payment: Payment, user_id: uuid.UUID | None
) -> WhatsAppMessage:
    invoice = (
        await session.execute(
            invoice_query_for(business.id).where(Invoice.id == payment.invoice_id)
        )
    ).scalar_one()
    phone, window = await check_recipient(session, business.id, invoice.customer)
    params = [
        first_name(invoice.customer),
        _biz_name(business),
        _money(payment.amount),
        invoice.number or "",
        _money(invoice.balance),
    ]
    msg = _message(
        business.id,
        invoice.customer,
        phone,
        user_id,
        window=window,
        template=TEMPLATES["payment_received"],
        params=params,
        doc_type="receipt",
        doc_id=invoice.id,
        doc_label=invoice.number,
        attach_pdf=False,
        extra={"payment_id": str(payment.id)},
    )
    return await _save(session, msg, user_id)


async def queue_reply(
    session: AsyncSession, business: Business, customer: Customer, body: str, user_id: uuid.UUID
) -> WhatsAppMessage:
    require_enabled()
    if not customer.phone_whatsapp:
        raise WhatsAppSendError(f"Add a WhatsApp number for {customer.name} first.", 422)
    check_not_opted_out(customer)
    if window_open_until(await last_inbound_at(session, business.id, customer.id)) is None:
        raise WhatsAppSendError(
            "It's been more than 24 hours since their last message, so WhatsApp only allows "
            "approved templates: send an invoice, statement or reminder instead."
        )
    msg = _message(
        business.id,
        customer,
        customer.phone_whatsapp,
        user_id,
        window=True,
        template=None,
        params=[],
        doc_type=None,
        doc_id=None,
        doc_label=None,
        text=body,
    )
    return await _save(session, msg, user_id)


# --- delivery (worker) ----------------------------------------------------------------


async def _source_quote_number(session: AsyncSession, invoice: Invoice) -> str | None:
    if not invoice.source_quote_id:
        return None
    number: str | None = (
        await session.execute(select(Quote.number).where(Quote.id == invoice.source_quote_id))
    ).scalar_one_or_none()
    return number


async def _render_pdf(
    session: AsyncSession, business: Business, msg: WhatsAppMessage
) -> tuple[bytes, str]:
    if msg.doc_type in ("invoice", "reminder"):
        inv = (
            await session.execute(invoice_query_for(business.id).where(Invoice.id == msg.doc_id))
        ).scalar_one()
        ref = await _source_quote_number(session, inv)
        pay = await payments.pay_url_for(session, business, inv)
        pdf = await rendering.render_pdf(
            "invoice", business, inv, source_quote_number=ref, pay_url=pay
        )
        return pdf, rendering.pdf_filename("invoice", business, inv)
    if msg.doc_type == "quote":
        q = (
            await session.execute(quote_query_for(business.id).where(Quote.id == msg.doc_id))
        ).scalar_one()
        return await rendering.render_pdf("quote", business, q), rendering.pdf_filename(
            "quote", business, q
        )
    if msg.doc_type == "delivery_note":
        note = await deliveries.get_note(session, business.id, msg.doc_id or uuid.uuid4())
        return await rendering.render_delivery_pdf(business, note), f"{note.number}.pdf"
    if msg.doc_type == "statement":
        customer = (
            await session.execute(
                select(Customer).where(
                    Customer.id == msg.doc_id, Customer.business_id == business.id
                )
            )
        ).scalar_one()
        start = date.fromisoformat(msg.params["start"])
        end = date.fromisoformat(msg.params["end"])
        st = await statement_for(session, business.id, customer, start, end)
        name = "".join(ch for ch in customer.name if ch.isalnum())[:40] or "customer"
        return (
            await rendering.render_statement_pdf(business, customer, st),
            f"Statement-{name}-{end.isoformat()}.pdf",
        )
    if msg.doc_type == "report":
        report = (
            await session.execute(
                select(MonthlyReport).where(
                    MonthlyReport.id == msg.doc_id, MonthlyReport.business_id == business.id
                )
            )
        ).scalar_one()
        return await rendering.render_report_pdf(business, report), f"Report-{report.period}.pdf"
    raise ValueError(f"No PDF for {msg.doc_type}")


async def deliver(
    session: AsyncSession, message_id: uuid.UUID, *, final_attempt: bool = True
) -> str:
    """Send one queued message. Returns its final status. Raises TransientSendError to retry."""
    msg = (
        await session.execute(
            select(WhatsAppMessage).where(WhatsAppMessage.id == message_id).with_for_update()
        )
    ).scalar_one_or_none()
    if msg is None or msg.status is not WaStatus.queued:
        return msg.status.value if msg else "missing"
    business = await session.get(Business, msg.business_id)
    assert business is not None  # noqa: S101 - FK guarantees it

    try:
        if msg.kind is WaKind.text:
            wa_id = await wa.send_text(msg.phone, msg.body)
        else:
            document = None
            if msg.doc_type and msg.doc_type not in (
                "receipt",
                "refund",
                "delivery_confirmation",
            ):
                pdf, filename = await _render_pdf(session, business, msg)
                document = (await wa.upload_media(pdf, filename), filename)
            if msg.kind is WaKind.document and document:
                wa_id = await wa.send_document(msg.phone, document[0], document[1], msg.body)
            else:
                template = TEMPLATES[msg.template_name or ""]
                wa_id = await wa.send_template(
                    msg.phone,
                    template.name,
                    list(msg.params.get("body") or []),
                    document=document if template.header_document else None,
                    button_param=msg.params.get("button") if template.button else None,
                    quick_replies=msg.params.get("quick_replies"),
                )
    except wa.WhatsAppError as exc:
        if exc.transient and not final_attempt:
            await session.rollback()
            raise TransientSendError(exc.message) from exc
        msg.status = WaStatus.failed
        msg.error = exc.message[:500]
        await session.commit()
        log.warning("WhatsApp send %s failed: %s (code %s)", msg.id, exc.message, exc.code)
        return msg.status.value

    msg.wa_message_id = wa_id
    msg.status = WaStatus.sent
    msg.sent_at = _now()
    if reminder_id := msg.params.get("reminder_id"):
        await session.execute(
            update(Reminder)
            .where(Reminder.id == uuid.UUID(reminder_id), Reminder.business_id == msg.business_id)
            .values(status=ReminderStatus.sent, sent_at=msg.sent_at)
        )
    await session.commit()
    return msg.status.value


# --- dispatch: ARQ when Redis is there, in-process otherwise --------------------------

Dispatcher = Callable[[uuid.UUID], Awaitable[None]]
_pool: Any = None
_background: set[asyncio.Task[None]] = set()


async def _deliver_in_process(message_id: uuid.UUID) -> None:
    from app.core.db import SessionLocal

    for attempt in range(1, MAX_TRIES + 1):
        try:
            async with SessionLocal() as session:
                await deliver(session, message_id, final_attempt=attempt == MAX_TRIES)
            return
        except TransientSendError:
            await asyncio.sleep(5 * attempt)
        except Exception:
            log.exception("WhatsApp in-process delivery of %s crashed", message_id)
            return


async def _get_pool() -> Any:
    global _pool
    if _pool is None:
        from arq import create_pool
        from arq.connections import RedisSettings

        settings = RedisSettings.from_dsn(get_settings().redis_url)
        settings.conn_retries = 0
        settings.conn_timeout = 2
        _pool = await create_pool(settings)
    return _pool


def _drop_pool() -> None:
    global _pool
    _pool = None


async def dispatch(message_id: uuid.UUID) -> None:
    """Hand a queued message to the worker. Falls back to sending in this process if Redis
    isn't reachable, so local development works without the worker running."""
    try:
        await (await _get_pool()).enqueue_job(
            "send_whatsapp", str(message_id), _job_id=f"wa:{message_id}"
        )
    except Exception as exc:  # Redis down or not installed: don't lose the message
        _drop_pool()
        log.warning("Queue unavailable (%s); sending WhatsApp message in-process", exc)
        task = asyncio.create_task(_deliver_in_process(message_id))
        _background.add(task)
        task.add_done_callback(_background.discard)


def get_dispatcher() -> Dispatcher:
    """FastAPI dependency (tests override it to deliver synchronously)."""
    return dispatch


# --- webhook --------------------------------------------------------------------------


# --- photos of signed delivery notes --------------------------------------------------


@dataclass(frozen=True)
class PhotoJob:
    """An inbound photo that may be a signed delivery note. Read outside the webhook request:
    Meta wants its answer within seconds."""

    media_id: str
    wa_message_id: str
    phone: str
    known: bool  # an existing customer: their photo may simply be part of a conversation


PhotoDispatcher = Callable[[PhotoJob], Awaitable[None]]


async def _answer(phone: str, text: str) -> None:
    """Reply to whoever sent the photo (often a driver, not a customer). Best effort."""
    try:
        await wa.send_text(phone, text)
    except wa.WhatsAppError as exc:
        log.info("Couldn't answer a delivery photo (code %s)", exc.code)


async def process_photo(
    session: AsyncSession, job: PhotoJob, dispatch_fn: Dispatcher | None = None
) -> str:
    """Find the QR code and attach the photo to its delivery note. Raises TransientSendError
    when WhatsApp is briefly unavailable."""
    try:
        data, _ = await wa.download_media(job.media_id)
    except wa.WhatsAppError as exc:
        if exc.transient:
            raise TransientSendError(exc.message) from exc
        return "unavailable"
    note_id = await asyncio.to_thread(find_note_id, data)
    if note_id is None:
        if job.known:
            return "not_a_delivery_note"
        await _answer(
            job.phone,
            "We couldn't read a delivery note code in that photo. Lay the page flat in good "
            "light, get the whole page in the picture including the square code, and send it "
            "again.",
        )
        return "unreadable"
    try:
        note = await deliveries.save_photo(session, note_id, data, job.wa_message_id)
    except (DocumentError, BadImageError) as exc:
        await _answer(job.phone, f"We couldn't save that delivery note: {exc}")
        return "refused"
    if note is None:
        return "duplicate"
    number, by_customer = note.number, note.customer.phone_whatsapp == job.phone
    business_id = note.business_id
    await _answer(job.phone, f"Thank you. Delivery note {number} has been received.")
    if not by_customer:
        message_id = await ask_customer_to_confirm(session, business_id, note_id)
        if message_id:
            await (dispatch_fn or dispatch)(message_id)
    return "attached"


async def _process_photo_here(job: PhotoJob) -> None:
    from app.core.db import SessionLocal

    async with SessionLocal() as session:
        try:
            await process_photo(session, job)
        except TransientSendError:
            log.warning("A delivery photo couldn't be downloaded and there's no worker to retry")


async def dispatch_photo(job: PhotoJob) -> None:
    """Hand the photo to the worker, or read it in this process if Redis isn't reachable."""
    try:
        pool = await _get_pool()
        await pool.enqueue_job(
            "delivery_photo",
            job.media_id,
            job.wa_message_id,
            job.phone,
            job.known,
            _job_id=f"dnp:{job.wa_message_id}",
        )
    except Exception as exc:
        _drop_pool()
        log.warning("Queue unavailable (%s); reading the photo in-process", type(exc).__name__)
        task = asyncio.create_task(_process_photo_here(job))
        _background.add(task)
        task.add_done_callback(_background.discard)


def get_photo_dispatcher() -> PhotoDispatcher:
    return dispatch_photo


async def _delivery_button(
    session: AsyncSession, m: wa.InboundMessage
) -> tuple[uuid.UUID, uuid.UUID] | None:
    """The customer tapped Received or Problem. Returns the (business, customer) it's about, so
    the reply lands in the right conversation even when businesses share one number."""
    parts = (m.payload or "").split(":")
    if len(parts) != 3 or parts[0] != "dn" or parts[1] not in ("ok", "problem"):
        return None
    note_id = parse_token(parts[2])
    if note_id is None:
        return None
    business_id = await session.scalar(
        select(DeliveryNote.business_id).where(DeliveryNote.id == note_id)
    )
    if business_id is None:
        return None
    try:
        note = await deliveries.get_note(session, business_id, note_id, lock=True)
    except NotFoundError:
        return None
    if note.customer.phone_whatsapp != m.phone:
        return None  # forwarded to somebody else
    deliveries.customer_reply(session, note, received=parts[1] == "ok")
    return business_id, note.customer_id


async def _route_inbound(session: AsyncSession, phone: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    """Which business and customer an inbound number belongs to.

    With one platform number shared by many businesses (MVP), the most recent conversation
    with that number wins; otherwise a customer record with that number.
    """
    recent = (
        await session.execute(
            select(WhatsAppMessage.business_id, WhatsAppMessage.customer_id)
            .where(WhatsAppMessage.phone == phone, WhatsAppMessage.customer_id.is_not(None))
            .order_by(WhatsAppMessage.created_at.desc())
            .limit(1)
        )
    ).first()
    if recent and recent[1] is not None:
        return recent[0], recent[1]
    customer = (
        await session.execute(
            select(Customer.business_id, Customer.id)
            .where(Customer.phone_whatsapp == phone)
            .order_by(Customer.updated_at.desc())
            .limit(1)
        )
    ).first()
    return (customer[0], customer[1]) if customer else None


# Replies to STOP / START. Their message opened the 24-hour window, so free text is allowed.
CONSENT_DOC_TYPE = "consent"  # not metered by plans: confirming an opt-out is a legal duty
STOP_REPLY = (
    "You've been unsubscribed. {business} won't send you WhatsApp messages any more. "
    "Reply START if you change your mind."
)
START_REPLY = (
    "You're subscribed again. {business} can send you quotes, invoices and reminders on "
    "WhatsApp. Reply STOP at any time to opt out."
)


async def _apply_keywords(
    session: AsyncSession,
    business_id: uuid.UUID,
    customer_id: uuid.UUID,
    text: str,
    phone: str,
) -> WhatsAppMessage | None:
    """Handle STOP / START. Returns the confirmation to send, if consent changed."""
    word = " ".join(text.strip().upper().split())
    if word not in _STOP_WORDS and word not in _START_WORDS:
        return None
    customer = await session.get(Customer, customer_id)
    business = await session.get(Business, business_id)
    if customer is None or business is None:
        return None
    opt_in = word in _START_WORDS
    opted_out = customer.whatsapp_opted_out_at is not None
    # STOP is recorded even from a customer who never opted in: it must outlast the window.
    if customer.whatsapp_opt_in == opt_in and opted_out != opt_in:
        return None  # no change: don't answer every repeated STOP
    customer.whatsapp_opt_in = opt_in
    customer.whatsapp_opt_in_at = _now() if opt_in else None
    customer.whatsapp_opted_out_at = None if opt_in else _now()
    audit.record(
        session,
        action="customer.whatsapp_opt_in_changed",
        entity_type="customer",
        entity_id=customer_id,
        business_id=business_id,
        user_id=None,
        data={"opt_in": opt_in, "source": "whatsapp_keyword"},
    )
    # Straight onto the session: no opt-out check (this is the one message allowed after
    # STOP) and no plan quota.
    reply = WhatsAppMessage(
        business_id=business_id,
        customer_id=customer_id,
        direction=WaDirection.outbound,
        kind=WaKind.text,
        status=WaStatus.queued,
        phone=phone,
        body=(START_REPLY if opt_in else STOP_REPLY).format(business=_biz_name(business)),
        params={},
        doc_type=CONSENT_DOC_TYPE,
    )
    session.add(reply)
    return reply


async def handle_webhook(
    session: AsyncSession,
    batch: wa.WebhookBatch,
    dispatch_fn: Dispatcher | None = None,
    photo_fn: PhotoDispatcher | None = None,
) -> dict[str, int]:
    counts = {"messages": 0, "unrouted": 0, "statuses": 0}
    replies: list[WhatsAppMessage] = []
    photos: list[PhotoJob] = []

    for st in batch.statuses:
        msg = (
            await session.execute(
                select(WhatsAppMessage).where(WhatsAppMessage.wa_message_id == st.wa_message_id)
            )
        ).scalar_one_or_none()
        if msg is None:
            continue
        try:
            new = WaStatus(st.status)
        except ValueError:
            continue
        if STATUS_RANK[new] < STATUS_RANK[msg.status]:
            continue  # out-of-order webhook: never move backwards
        msg.status = new
        if new is WaStatus.delivered:
            msg.delivered_at = st.at
        elif new is WaStatus.read:
            msg.read_at = st.at
            msg.delivered_at = msg.delivered_at or st.at
        elif new is WaStatus.failed:
            msg.error = (st.error or "WhatsApp couldn't deliver this message.")[:500]
            if reminder_id := msg.params.get("reminder_id"):
                # Put the reminder back on the owner's list.
                await session.execute(
                    update(Reminder)
                    .where(Reminder.id == uuid.UUID(reminder_id))
                    .values(status=ReminderStatus.due, sent_at=None)
                )
        counts["statuses"] += 1

    for m in batch.messages:
        exists = (
            await session.execute(
                select(WhatsAppMessage.id).where(WhatsAppMessage.wa_message_id == m.wa_message_id)
            )
        ).first()
        if exists:
            continue  # Meta retries webhooks: each message once
        route = await _delivery_button(session, m) or await _route_inbound(session, m.phone)
        if m.media_id and (m.media_mime or "").startswith("image/") and m.type != "sticker":
            photos.append(PhotoJob(m.media_id, m.wa_message_id, m.phone, route is not None))
        if route is None:
            counts["unrouted"] += 1
            log.info("Inbound WhatsApp from an unknown number; not stored")
            continue
        business_id, customer_id = route
        session.add(
            WhatsAppMessage(
                business_id=business_id,
                customer_id=customer_id,
                direction=WaDirection.inbound,
                kind=WaKind.media if m.media_id else WaKind.text,
                status=WaStatus.received,
                phone=m.phone,
                body=m.text,
                params={"profile_name": m.profile_name} if m.profile_name else {},
                media_id=m.media_id,
                media_type=m.type if m.media_id else None,
                media_mime=m.media_mime,
                media_filename=m.media_filename,
                wa_message_id=m.wa_message_id,
                sent_at=m.at,  # when the customer sent it; created_at is when we received it
            )
        )
        reply = await _apply_keywords(session, business_id, customer_id, m.text, m.phone)
        if reply is not None:
            replies.append(reply)
        counts["messages"] += 1

    await session.flush()
    reply_ids = [r.id for r in replies]
    await session.commit()
    for message_id in reply_ids:
        await (dispatch_fn or dispatch)(message_id)
    for job in photos:
        await (photo_fn or dispatch_photo)(job)
    return counts


# --- inbox ----------------------------------------------------------------------------


@dataclass
class Conversation:
    customer: Customer
    last: WhatsAppMessage
    unread: int
    window_until: datetime | None


async def conversations(
    session: AsyncSession, business_id: uuid.UUID, q: str | None = None
) -> list[Conversation]:
    latest = (
        select(
            WhatsAppMessage.customer_id.label("cid"),
            func.max(WhatsAppMessage.created_at).label("last_at"),
        )
        .where(WhatsAppMessage.business_id == business_id, WhatsAppMessage.customer_id.is_not(None))
        .group_by(WhatsAppMessage.customer_id)
        .subquery()
    )
    stmt = (
        select(WhatsAppMessage, Customer)
        .join(
            latest,
            (WhatsAppMessage.customer_id == latest.c.cid)
            & (WhatsAppMessage.created_at == latest.c.last_at),
        )
        .join(Customer, Customer.id == WhatsAppMessage.customer_id)
        .where(WhatsAppMessage.business_id == business_id)
        .order_by(WhatsAppMessage.created_at.desc())
        .limit(200)
    )
    if q and q.strip():
        term = f"%{q.strip()}%"
        stmt = stmt.where(or_(Customer.name.ilike(term), Customer.phone_whatsapp.ilike(term)))
    rows = (await session.execute(stmt)).all()

    inbound = (
        await session.execute(
            select(
                WhatsAppMessage.customer_id,
                func.count().filter(WhatsAppMessage.seen_at.is_(None)),
                func.max(WhatsAppMessage.created_at),
            )
            .where(
                WhatsAppMessage.business_id == business_id,
                WhatsAppMessage.direction == WaDirection.inbound,
            )
            .group_by(WhatsAppMessage.customer_id)
        )
    ).all()
    stats = {cid: (unread, last) for cid, unread, last in inbound}

    seen: set[uuid.UUID] = set()
    out = []
    for msg, customer in rows:
        if customer.id in seen:  # two messages with the same timestamp
            continue
        seen.add(customer.id)
        unread, last_in = stats.get(customer.id, (0, None))
        out.append(Conversation(customer, msg, int(unread or 0), window_open_until(last_in)))
    return out


async def unread_total(session: AsyncSession, business_id: uuid.UUID) -> int:
    return int(
        (
            await session.execute(
                select(func.count()).where(
                    WhatsAppMessage.business_id == business_id,
                    WhatsAppMessage.direction == WaDirection.inbound,
                    WhatsAppMessage.seen_at.is_(None),
                )
            )
        ).scalar_one()
    )


async def thread(
    session: AsyncSession, business_id: uuid.UUID, customer_id: uuid.UUID, limit: int = 100
) -> list[WhatsAppMessage]:
    rows = (
        await session.execute(
            select(WhatsAppMessage)
            .where(
                WhatsAppMessage.business_id == business_id,
                WhatsAppMessage.customer_id == customer_id,
            )
            .order_by(WhatsAppMessage.created_at.desc())
            .limit(limit)
        )
    ).scalars()
    return list(reversed(list(rows)))


async def mark_seen(session: AsyncSession, business_id: uuid.UUID, customer_id: uuid.UUID) -> int:
    result = await session.execute(
        update(WhatsAppMessage)
        .where(
            WhatsAppMessage.business_id == business_id,
            WhatsAppMessage.customer_id == customer_id,
            WhatsAppMessage.direction == WaDirection.inbound,
            WhatsAppMessage.seen_at.is_(None),
        )
        .values(seen_at=_now())
    )
    await session.commit()
    return int(getattr(result, "rowcount", 0) or 0)


async def for_document(
    session: AsyncSession,
    business_id: uuid.UUID,
    doc_type: Literal["invoice", "quote", "statement"],
    doc_id: uuid.UUID,
) -> list[WhatsAppMessage]:
    types = ["invoice", "reminder", "receipt"] if doc_type == "invoice" else [doc_type]
    return list(
        (
            await session.execute(
                select(WhatsAppMessage)
                .where(
                    WhatsAppMessage.business_id == business_id,
                    WhatsAppMessage.doc_type.in_(types),
                    WhatsAppMessage.doc_id == doc_id,
                    WhatsAppMessage.direction == WaDirection.outbound,
                )
                .order_by(WhatsAppMessage.created_at.desc())
                .limit(50)
            )
        ).scalars()
    )


async def get_message(
    session: AsyncSession, business_id: uuid.UUID, message_id: uuid.UUID
) -> WhatsAppMessage:
    msg = (
        await session.execute(
            select(WhatsAppMessage).where(
                WhatsAppMessage.id == message_id, WhatsAppMessage.business_id == business_id
            )
        )
    ).scalar_one_or_none()
    if msg is None:
        raise WhatsAppSendError("Message not found", 404)
    return msg


# --- automation (worker) --------------------------------------------------------------


async def queue_auto_reminders(session: AsyncSession, today: date) -> list[uuid.UUID]:
    """Send today's due WhatsApp reminders for businesses that switched on automatic sending."""
    if not get_settings().whatsapp_enabled:
        return []
    businesses = (
        (await session.execute(select(Business).where(Business.wa_auto_reminders.is_(True))))
        .scalars()
        .all()
    )
    queued: list[uuid.UUID] = []
    for business in businesses:
        if not plans.effective_plan(business).auto_reminders:
            continue
        reminders = (
            (
                await session.execute(
                    select(Reminder).where(
                        Reminder.business_id == business.id,
                        Reminder.status == ReminderStatus.due,
                        Reminder.channel == ReminderChannel.whatsapp,
                        Reminder.rule_id.is_not(None),  # rule-based only, never ad-hoc ones
                    )
                )
            )
            .scalars()
            .all()
        )
        if not reminders:
            continue
        # Skip reminders that already have a message on its way or delivered.
        pending = {
            m.params.get("reminder_id")
            for m in (
                await session.execute(
                    select(WhatsAppMessage).where(
                        WhatsAppMessage.business_id == business.id,
                        WhatsAppMessage.doc_type == "reminder",
                        WhatsAppMessage.status != WaStatus.failed,
                    )
                )
            ).scalars()
        }
        for r in reminders:
            if str(r.id) in pending:
                continue
            try:
                msg = await queue_reminder(session, business, r, None)
            except (WhatsAppSendError, plans.PlanLimitError) as exc:
                log.info("Auto reminder %s not sent: %s", r.id, exc.message)
                await session.rollback()
                continue
            queued.append(msg.id)
    return queued


async def queue_monthly_reports(session: AsyncSession, period: str) -> list[uuid.UUID]:
    """WhatsApp each owner their monthly report (template `monthly_report`)."""
    if not get_settings().whatsapp_enabled:
        return []
    from app.services.monthly_reports import period_label

    reports = (
        await session.execute(
            select(MonthlyReport, Business)
            .join(Business, Business.id == MonthlyReport.business_id)
            .where(MonthlyReport.period == period, Business.wa_monthly_report.is_(True))
        )
    ).all()
    queued: list[uuid.UUID] = []
    for report, business in reports:
        already = (
            await session.execute(
                select(WhatsAppMessage.id).where(
                    WhatsAppMessage.doc_type == "report", WhatsAppMessage.doc_id == report.id
                )
            )
        ).first()
        if already:
            continue
        owners = (
            await session.execute(
                select(User)
                .join(Membership, Membership.user_id == User.id)
                .where(
                    Membership.business_id == business.id, Membership.role == MembershipRole.owner
                )
            )
        ).scalars()
        # Owners' own numbers; without any, the business number (usually the owner's mobile).
        recipients: dict[str, str] = {}
        for owner in owners:
            try:
                recipients.setdefault(normalize_phone(owner.phone or ""), owner.name)
            except ValueError:
                continue
        if not recipients and business.phone:
            try:
                recipients[normalize_phone(business.phone)] = ""
            except ValueError:
                pass
        m = report.metrics
        for phone, name in recipients.items():
            params = [
                name.split()[0] if name.strip() else "there",
                period_label(period),
                _biz_name(business),
                _money(Decimal(str(m.get("revenue", "0")))),
                _money(Decimal(str(m.get("collected", "0")))),
                _money(Decimal(str(m.get("outstanding", "0")))),
            ]
            msg = _message(
                business.id,
                None,
                phone,
                None,
                window=False,
                template=TEMPLATES["monthly_report"],
                params=params,
                doc_type="report",
                doc_id=report.id,
                doc_label=period_label(period),
            )
            queued.append((await _save(session, msg, None)).id)
    return queued


async def load_customer(
    session: AsyncSession, business_id: uuid.UUID, customer_id: uuid.UUID
) -> Customer:
    customer = (
        await session.execute(
            select(Customer).where(Customer.id == customer_id, Customer.business_id == business_id)
        )
    ).scalar_one_or_none()
    if customer is None:
        raise WhatsAppSendError("Customer not found", 404)
    return customer


async def load_reminder(
    session: AsyncSession, business_id: uuid.UUID, reminder_id: uuid.UUID
) -> Reminder:
    r = (
        await session.execute(
            select(Reminder).where(Reminder.id == reminder_id, Reminder.business_id == business_id)
        )
    ).scalar_one_or_none()
    if r is None:
        raise WhatsAppSendError("Reminder not found", 404)
    return r


async def load_payment(
    session: AsyncSession, business_id: uuid.UUID, payment_id: uuid.UUID
) -> Payment:
    p = (
        await session.execute(
            select(Payment).where(Payment.id == payment_id, Payment.business_id == business_id)
        )
    ).scalar_one_or_none()
    if p is None:
        raise WhatsAppSendError("Payment not found", 404)
    return p
