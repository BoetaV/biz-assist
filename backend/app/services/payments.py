"""Online payments: "Pay now" on an invoice, settled automatically when the provider tells us.

Flow: the customer opens the invoice link (/d/<token>), presses Pay now, and we create (or
reuse) a payment link for the current balance with the business's own Yoco or PayFast account.
The provider then calls our webhook; after checking it really came from them (signature, and
for PayFast a server-to-server confirmation) we record the payment on the invoice. Each provider
payment id is recorded at most once, however often the webhook is delivered.

Money is never trusted from the browser: return URLs only show a "thank you" page.
"""

import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.crypto import decrypt_json, encrypt_json
from app.core.deps import BusinessContext
from app.integrations import payfast, yoco
from app.models import (
    Business,
    Invoice,
    InvoiceStatus,
    Payment,
    PaymentAccount,
    PaymentLink,
    PaymentLinkStatus,
    PaymentMethod,
    PaymentProvider,
)
from app.services import audit, share_links
from app.services.documents import invoice_query_for, settle, today_sa
from app.services.formatting import format_zar

log = logging.getLogger(__name__)

PAYABLE = (InvoiceStatus.sent, InvoiceStatus.partially_paid)
PROVIDER_LABEL = {PaymentProvider.yoco: "Yoco", PaymentProvider.payfast: "PayFast"}


class PaymentsError(Exception):
    def __init__(self, message: str, status_code: int = 409) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _now() -> datetime:
    return datetime.now(UTC)


def _sa_date(at: datetime) -> date:
    return at.astimezone(ZoneInfo(get_settings().timezone)).date()


def _money(v: Decimal) -> str:
    return format_zar(v).replace(chr(0xA0), " ")


def yoco_webhook_url(business_id: uuid.UUID) -> str:
    return f"{get_settings().public_api_base}/api/v1/webhooks/yoco/{business_id}"


def payfast_notify_url(business_id: uuid.UUID) -> str:
    return f"{get_settings().public_api_base}/api/v1/webhooks/payfast/{business_id}"


# --- accounts -------------------------------------------------------------------------


async def accounts(session: AsyncSession, business_id: uuid.UUID) -> list[PaymentAccount]:
    return list(
        (
            await session.execute(
                select(PaymentAccount)
                .where(PaymentAccount.business_id == business_id)
                .order_by(PaymentAccount.provider)
            )
        ).scalars()
    )


async def _account(
    session: AsyncSession, business_id: uuid.UUID, provider: PaymentProvider
) -> PaymentAccount | None:
    return (
        await session.execute(
            select(PaymentAccount).where(
                PaymentAccount.business_id == business_id, PaymentAccount.provider == provider
            )
        )
    ).scalar_one_or_none()


async def active_account(session: AsyncSession, business: Business) -> PaymentAccount | None:
    """The account "Pay now" uses: the preferred one if connected, else whichever is."""
    connected = await accounts(session, business.id)
    for acc in connected:
        if acc.provider.value == business.payment_provider:
            return acc
    return connected[0] if connected else None


def _audit(ctx: BusinessContext, session: AsyncSession, action: str, provider: str) -> None:
    audit.record(
        session,
        action=action,
        entity_type="business",
        entity_id=ctx.business_id,
        business_id=ctx.business_id,
        user_id=ctx.user.id,
        data={"provider": provider},
    )


async def connect_yoco(
    session: AsyncSession, ctx: BusinessContext, secret_key: str
) -> PaymentAccount:
    """Check the key by registering our webhook with it; Yoco hands back the signing secret."""
    existing = await _account(session, ctx.business_id, PaymentProvider.yoco)
    try:
        hook = await yoco.register_webhook(
            secret_key, name=f"biz-assist-{ctx.business_id}", url=yoco_webhook_url(ctx.business_id)
        )
    except yoco.YocoError as exc:
        raise PaymentsError(exc.message, 422) from exc
    if not hook.get("secret") or not hook.get("id"):
        raise PaymentsError("Yoco didn't return a webhook secret. Try again.", 502)
    if existing:
        await _remove_yoco_webhook(existing)  # the old key's webhook: don't leave it behind
    else:
        existing = PaymentAccount(business_id=ctx.business_id, provider=PaymentProvider.yoco)
        session.add(existing)
    mode = "test" if hook.get("mode") == "test" else "live"
    existing.credentials = encrypt_json(
        {"secret_key": secret_key, "webhook_secret": hook["secret"]}
    )
    existing.mode = mode
    existing.label = f"Yoco {'test' if mode == 'test' else 'live'} key …{secret_key[-4:]}"
    existing.webhook_id = str(hook["id"])
    await _prefer_if_first(session, ctx.business, PaymentProvider.yoco)
    _audit(ctx, session, "payments.connected", "yoco")
    await session.commit()
    await session.refresh(existing)
    return existing


async def connect_payfast(
    session: AsyncSession,
    ctx: BusinessContext,
    *,
    merchant_id: str,
    merchant_key: str,
    passphrase: str | None,
    sandbox: bool,
) -> PaymentAccount:
    account = await _account(session, ctx.business_id, PaymentProvider.payfast)
    if account is None:
        account = PaymentAccount(business_id=ctx.business_id, provider=PaymentProvider.payfast)
        session.add(account)
    account.credentials = encrypt_json(
        {
            "merchant_id": merchant_id,
            "merchant_key": merchant_key,
            "passphrase": passphrase or "",
            "sandbox": sandbox,
        }
    )
    account.mode = "test" if sandbox else "live"
    account.label = f"PayFast {'sandbox ' if sandbox else ''}merchant {merchant_id}"
    account.webhook_id = None
    await _prefer_if_first(session, ctx.business, PaymentProvider.payfast)
    _audit(ctx, session, "payments.connected", "payfast")
    await session.commit()
    await session.refresh(account)
    return account


async def _prefer_if_first(
    session: AsyncSession, business: Business, provider: PaymentProvider
) -> None:
    if not business.payment_provider:
        business.payment_provider = provider.value


async def _remove_yoco_webhook(account: PaymentAccount) -> None:
    if not account.webhook_id:
        return
    try:
        creds = decrypt_json(account.credentials)
        await yoco.delete_webhook(creds["secret_key"], account.webhook_id)
    except Exception as exc:  # best effort: the key may already be revoked
        log.info("Couldn't remove Yoco webhook %s: %s", account.webhook_id, exc)


async def disconnect(
    session: AsyncSession, ctx: BusinessContext, provider: PaymentProvider
) -> None:
    account = await _account(session, ctx.business_id, provider)
    if account is None:
        return
    if provider is PaymentProvider.yoco:
        await _remove_yoco_webhook(account)
    await session.delete(account)
    # Open links can't be paid any more through us: close them.
    links = (
        await session.execute(
            select(PaymentLink).where(
                PaymentLink.business_id == ctx.business_id,
                PaymentLink.provider == provider,
                PaymentLink.status == PaymentLinkStatus.open,
            )
        )
    ).scalars()
    for link in links:
        link.status = PaymentLinkStatus.superseded
    if ctx.business.payment_provider == provider.value:
        others = [a for a in await accounts(session, ctx.business_id) if a.provider != provider]
        ctx.business.payment_provider = others[0].provider.value if others else None
    _audit(ctx, session, "payments.disconnected", provider.value)
    await session.commit()


async def set_preferred(
    session: AsyncSession, ctx: BusinessContext, provider: PaymentProvider
) -> None:
    if await _account(session, ctx.business_id, provider) is None:
        raise PaymentsError(f"Connect {PROVIDER_LABEL[provider]} first.", 422)
    ctx.business.payment_provider = provider.value
    await session.commit()


# --- paying ---------------------------------------------------------------------------


def is_payable(invoice: Invoice) -> bool:
    return invoice.status in PAYABLE and invoice.balance > 0 and invoice.number is not None


async def pay_url_for(session: AsyncSession, business: Business, invoice: Invoice) -> str | None:
    """The link printed on the invoice PDF ("Pay online"), when online payment is possible."""
    if not is_payable(invoice) or await active_account(session, business) is None:
        return None
    return share_links.share_url("invoice", invoice.id)


@dataclass
class PayAction:
    """Where to send the customer's browser: a redirect (Yoco) or a form post (PayFast)."""

    provider: str
    method: Literal["GET", "POST"]
    url: str
    fields: dict[str, str] = field(default_factory=dict)


async def _load_invoice(session: AsyncSession, invoice_id: uuid.UUID) -> tuple[Business, Invoice]:
    bare = await session.get(Invoice, invoice_id)
    if bare is None:
        raise PaymentsError("This link isn't valid any more.", 404)
    business = await session.get(Business, bare.business_id)
    assert business is not None  # noqa: S101 - FK
    invoice = (
        await session.execute(
            invoice_query_for(business.id)
            .where(Invoice.id == invoice_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    return business, invoice


async def start_payment(session: AsyncSession, token: str) -> PayAction:
    try:
        kind, object_id = share_links.parse_token(token)
    except share_links.InvalidShareTokenError:
        raise PaymentsError("This link isn't valid any more.", 404) from None
    if kind != "invoice":
        raise PaymentsError("Only invoices can be paid online.", 422)
    business, invoice = await _load_invoice(session, object_id)
    if not is_payable(invoice):
        raise PaymentsError("There's nothing to pay on this invoice.")
    account = await active_account(session, business)
    if account is None:
        raise PaymentsError(
            f"{business.trading_name or business.name} doesn't take online payments yet. "
            "Please pay by EFT using the details on the invoice."
        )
    creds = decrypt_json(account.credentials)

    # Reuse the open link for exactly this balance; anything else is out of date.
    links = (
        await session.execute(
            select(PaymentLink).where(
                PaymentLink.invoice_id == invoice.id,
                PaymentLink.status == PaymentLinkStatus.open,
            )
        )
    ).scalars()
    reuse = None
    for link in links:
        if (
            reuse is None
            and link.provider == account.provider
            and link.amount == invoice.balance
            and link.mode == account.mode
        ):
            reuse = link
        else:
            link.status = PaymentLinkStatus.superseded

    page = share_links.share_url("invoice", invoice.id)
    if account.provider is PaymentProvider.yoco:
        if reuse and reuse.url:
            await session.commit()
            return PayAction("yoco", "GET", reuse.url)
        link_id = uuid.uuid4()
        try:
            checkout = await yoco.create_checkout(
                creds["secret_key"],
                amount=invoice.balance,
                success_url=f"{page}?paid=1",
                cancel_url=f"{page}?cancelled=1",
                failure_url=f"{page}?failed=1",
                metadata={
                    "linkId": str(link_id),
                    "invoiceId": str(invoice.id),
                    "invoiceNumber": invoice.number or "",
                },
                idempotency_key=str(link_id),
            )
        except yoco.YocoError as exc:
            await session.rollback()
            raise PaymentsError(
                f"Online payment isn't available right now ({exc.message})", 502
            ) from exc
        session.add(
            PaymentLink(
                id=link_id,
                business_id=business.id,
                invoice_id=invoice.id,
                provider=PaymentProvider.yoco,
                amount=invoice.balance,
                mode="test" if checkout.get("processingMode") == "test" else "live",
                provider_ref=str(checkout["id"]),
                url=str(checkout["redirectUrl"]),
            )
        )
        await session.commit()
        return PayAction("yoco", "GET", str(checkout["redirectUrl"]))

    # PayFast: a signed form the browser posts to PayFast.
    pf_link = reuse
    if pf_link is None:
        link_id = uuid.uuid4()
        pf_link = PaymentLink(
            id=link_id,
            business_id=business.id,
            invoice_id=invoice.id,
            provider=PaymentProvider.payfast,
            amount=invoice.balance,
            mode=account.mode,
            provider_ref=str(link_id),
        )
        session.add(pf_link)
    await session.commit()
    fields = {
        "merchant_id": creds["merchant_id"],
        "merchant_key": creds["merchant_key"],
        "return_url": f"{page}?paid=1",
        "cancel_url": f"{page}?cancelled=1",
        "notify_url": payfast_notify_url(business.id),
        "m_payment_id": str(pf_link.id),
        "amount": payfast.amount_str(invoice.balance),
        "item_name": f"Invoice {invoice.number}"[:100],
        "item_description": (business.trading_name or business.name)[:255],
        "custom_str1": str(invoice.id),
    }
    fields["signature"] = payfast.form_signature(fields, creds.get("passphrase"))
    return PayAction("payfast", "POST", payfast.process_url(bool(creds.get("sandbox"))), fields)


# --- reconciliation -------------------------------------------------------------------


async def reconcile(
    session: AsyncSession,
    link: PaymentLink,
    *,
    amount: Decimal,
    provider_ref: str,
    paid_at: datetime | None = None,
) -> Payment | None:
    """Record money the provider confirmed. Idempotent per provider payment id."""
    dup = (
        await session.execute(select(Payment.id).where(Payment.provider_ref == provider_ref))
    ).first()
    if dup or link.status is PaymentLinkStatus.paid:
        return None

    invoice = (
        await session.execute(
            invoice_query_for(link.business_id)
            .where(Invoice.id == link.invoice_id)
            .with_for_update(of=Invoice)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    label = PROVIDER_LABEL[link.provider]
    link.amount_received = amount
    link.paid_at = paid_at or _now()

    if invoice.status not in PAYABLE or invoice.balance <= 0:
        # Real money arrived for an invoice that no longer owes anything: the owner decides
        # (refund, or keep as credit once credit balances exist).
        link.status = PaymentLinkStatus.attention
        link.note = (
            f"{_money(amount)} was paid through {label}, but the invoice was already "
            f"{invoice.status.value}. Refund the customer or agree what to do with it."
        )[:300]
        payment = None
    else:
        applied = min(amount, invoice.balance)
        payment = Payment(
            business_id=invoice.business_id,
            invoice_id=invoice.id,
            customer_id=invoice.customer_id,
            amount=applied,
            method=PaymentMethod.payment_link,
            # Shown to people: the provider's own id, without our "yoco:" uniqueness prefix.
            reference=f"{label} {provider_ref.split(':', 1)[-1]}"[:100],
            paid_at=_sa_date(paid_at) if paid_at else today_sa(),
            recorded_by=None,
            provider=link.provider.value,
            provider_ref=provider_ref,
        )
        session.add(payment)
        await session.flush()
        invoice.amount_paid += applied
        settle(invoice)
        link.payment_id = payment.id
        if amount > applied:
            link.status = PaymentLinkStatus.attention
            link.note = (
                f"Overpaid by {_money(amount - applied)} through {label}. "
                "Refund the difference or agree what to do with it."
            )[:300]
        else:
            link.status = PaymentLinkStatus.paid

    audit.record(
        session,
        action="payment.received_online",
        entity_type="invoice",
        entity_id=invoice.id,
        business_id=invoice.business_id,
        user_id=None,
        data={"amount": str(amount), "provider": link.provider.value, "ref": provider_ref},
    )
    await session.commit()
    if payment is not None:
        await _send_receipt(session, invoice.business_id, payment)
    return payment


async def _send_receipt(session: AsyncSession, business_id: uuid.UUID, payment: Payment) -> None:
    """Thank the customer on WhatsApp when we can (connected, and they've agreed)."""
    from app.services import whatsapp

    if not get_settings().whatsapp_enabled:
        return
    business = await session.get(Business, business_id)
    if business is None:
        return
    try:
        msg = await whatsapp.queue_receipt(session, business, payment, None)
    except whatsapp.WhatsAppSendError as exc:
        log.info("No WhatsApp receipt for online payment: %s", exc.message)
        await session.rollback()
        return
    await whatsapp.dispatch(msg.id)


async def _link_by_ref(
    session: AsyncSession, business_id: uuid.UUID, provider: PaymentProvider, ref: str
) -> PaymentLink | None:
    return (
        await session.execute(
            select(PaymentLink).where(
                PaymentLink.business_id == business_id,
                PaymentLink.provider == provider,
                PaymentLink.provider_ref == ref,
            )
        )
    ).scalar_one_or_none()


async def handle_yoco_event(
    session: AsyncSession,
    business_id: uuid.UUID,
    raw_body: bytes,
    headers: dict[str, str],
) -> str:
    """Returns what happened (for logs). Raises PaymentsError(401) on a bad signature."""
    import json

    account = await _account(session, business_id, PaymentProvider.yoco)
    if account is None:
        raise PaymentsError("Unknown webhook", 404)
    creds = decrypt_json(account.credentials)
    if not yoco.verify_signature(raw_body, headers, creds.get("webhook_secret", "")):
        raise PaymentsError("Invalid signature", 401)
    event: dict[str, Any] = json.loads(raw_body)
    kind = event.get("type")
    if kind not in yoco.WEBHOOK_EVENTS:
        return "ignored"
    payload = event.get("payload") or {}
    if payload.get("mode") and payload["mode"] != account.mode:
        return "wrong_mode"  # a test payment can never settle a live invoice
    if kind != "payment.succeeded":
        from app.services import refunds

        return await refunds.handle_yoco(session, business_id, str(kind), payload)
    metadata = payload.get("metadata") or {}
    checkout_id = metadata.get("checkoutId")
    link = await _link_by_ref(session, business_id, PaymentProvider.yoco, str(checkout_id or ""))
    if link is None and metadata.get("linkId"):
        try:
            candidate = await session.get(PaymentLink, uuid.UUID(str(metadata["linkId"])))
        except ValueError:
            candidate = None
        if candidate and candidate.business_id == business_id:
            link = candidate
    if link is None:
        log.warning("Yoco payment for an unknown checkout %s", checkout_id)
        return "unknown_checkout"
    amount = Decimal(int(payload.get("amount", 0))) / 100
    created = payload.get("createdDate")
    paid_at = None
    if isinstance(created, str):
        try:
            paid_at = datetime.fromisoformat(created.replace("Z", "+00:00"))
        except ValueError:
            paid_at = None
    ref = str(payload.get("id") or event.get("id") or checkout_id)
    payment = await reconcile(
        session, link, amount=amount, provider_ref=f"yoco:{ref}", paid_at=paid_at
    )
    return "recorded" if payment else "noted"


async def handle_payfast_itn(
    session: AsyncSession, business_id: uuid.UUID, pairs: list[tuple[str, str]]
) -> str:
    account = await _account(session, business_id, PaymentProvider.payfast)
    if account is None:
        raise PaymentsError("Unknown notification", 404)
    creds = decrypt_json(account.credentials)
    data = dict(pairs)
    if not payfast.itn_signature_valid(pairs, creds.get("passphrase")):
        raise PaymentsError("Invalid signature", 401)
    if data.get("merchant_id") and data["merchant_id"] != creds["merchant_id"]:
        raise PaymentsError("Wrong merchant", 401)
    try:
        link_id = uuid.UUID(data.get("m_payment_id", ""))
    except ValueError:
        return "unknown_payment"
    link = await _link_by_ref(session, business_id, PaymentProvider.payfast, str(link_id))
    if link is None:
        return "unknown_payment"
    if data.get("payment_status") != "COMPLETE":
        return f"status_{data.get('payment_status', 'unknown').lower()}"
    try:
        gross = Decimal(data.get("amount_gross", ""))
    except ArithmeticError:
        raise PaymentsError("Bad amount", 400) from None
    if abs(gross - link.amount) > Decimal("0.01"):
        log.warning("PayFast amount %s doesn't match link %s (%s)", gross, link.id, link.amount)
        raise PaymentsError("Amount mismatch", 400)
    # Last: ask PayFast itself whether it sent this notification.
    try:
        valid = await payfast.confirm_with_payfast(pairs, bool(creds.get("sandbox")))
    except payfast.PayFastError as exc:
        raise PaymentsError(exc.message, 503) from exc  # non-2xx: PayFast will retry
    if not valid:
        raise PaymentsError("PayFast didn't confirm this notification", 401)
    ref = data.get("pf_payment_id") or str(link.id)
    payment = await reconcile(session, link, amount=gross, provider_ref=f"payfast:{ref}")
    return "recorded" if payment else "noted"


async def links_for_invoice(
    session: AsyncSession, business_id: uuid.UUID, invoice_id: uuid.UUID
) -> list[PaymentLink]:
    return list(
        (
            await session.execute(
                select(PaymentLink)
                .where(PaymentLink.business_id == business_id, PaymentLink.invoice_id == invoice_id)
                .order_by(PaymentLink.created_at.desc())
            )
        ).scalars()
    )


async def attention_links(session: AsyncSession, business_id: uuid.UUID) -> list[PaymentLink]:
    return list(
        (
            await session.execute(
                select(PaymentLink).where(
                    PaymentLink.business_id == business_id,
                    PaymentLink.status == PaymentLinkStatus.attention,
                )
            )
        ).scalars()
    )


async def resolve_link(
    session: AsyncSession, ctx: BusinessContext, link_id: uuid.UUID
) -> PaymentLink:
    """The owner has dealt with an overpayment / payment on a closed invoice."""
    link = (
        await session.execute(
            select(PaymentLink).where(
                PaymentLink.id == link_id, PaymentLink.business_id == ctx.business_id
            )
        )
    ).scalar_one_or_none()
    if link is None:
        raise PaymentsError("Payment link not found", 404)
    if link.status is not PaymentLinkStatus.attention:
        raise PaymentsError("Nothing to resolve on this payment.")
    link.status = PaymentLinkStatus.paid
    audit.record(
        session,
        action="payment_link.resolved",
        entity_type="invoice",
        entity_id=link.invoice_id,
        business_id=ctx.business_id,
        user_id=ctx.user.id,
        data={"link_id": str(link.id), "note": link.note},
    )
    await session.commit()
    await session.refresh(link)
    return link
