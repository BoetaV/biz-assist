"""Refunds, chargebacks and bank reversals (milestone 16).

The rule: the invoice only changes once the money has really moved.
- Yoco payments: we ask Yoco. "pending" until Yoco says it succeeded (their answer or webhook).
- Everything else (EFT, cash, card machine, PayFast): the owner pays it back first, in their
  bank or the PayFast dashboard, then records it here.
- Chargebacks and bank reversals have no webhook anywhere, so the owner reports them.

Each one either reopens the invoice (they still owe it) or comes with a credit note for the
same amount (they don't).
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_DOWN, Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.crypto import decrypt_json
from app.core.deps import BusinessContext
from app.integrations import yoco
from app.models import (
    Invoice,
    Membership,
    MembershipRole,
    Payment,
    PaymentAccount,
    PaymentLink,
    PaymentProvider,
    Refund,
    RefundKind,
    RefundOutcome,
    RefundStatus,
)
from app.schemas.document import CreditNoteIn, LineIn
from app.services import credit_notes, deliveries
from app.services.documents import (
    DocumentError,
    NotFoundError,
    _audit,
    get_invoice,
    settle,
    today_sa,
    vat_breakdown,
)
from app.services.formatting import format_zar
from app.services.totals import CENT, ZERO, LineInput, calculate

log = logging.getLogger(__name__)
LIVE = (RefundStatus.pending, RefundStatus.succeeded)


async def for_invoice(
    session: AsyncSession, business_id: uuid.UUID, invoice_id: uuid.UUID
) -> list[Refund]:
    return list(
        (
            await session.execute(
                select(Refund)
                .where(Refund.business_id == business_id, Refund.invoice_id == invoice_id)
                .order_by(Refund.created_at)
            )
        ).scalars()
    )


def refundable(payment: Payment, refunds: list[Refund]) -> Decimal:
    used = sum((r.amount for r in refunds if r.payment_id == payment.id and r.status in LIVE), ZERO)
    return payment.amount - used


async def has_refunds(session: AsyncSession, payment_id: uuid.UUID) -> bool:
    n = await session.scalar(
        select(func.count())
        .select_from(Refund)
        .where(Refund.payment_id == payment_id, Refund.status.in_(LIVE))
    )
    return bool(n)


async def _yoco_checkout(session: AsyncSession, payment: Payment) -> tuple[str, str] | None:
    """(secret key, checkout id) when this payment can be refunded through Yoco."""
    if payment.provider != PaymentProvider.yoco.value:
        return None
    link = await session.scalar(
        select(PaymentLink).where(
            PaymentLink.business_id == payment.business_id,
            PaymentLink.payment_id == payment.id,
            PaymentLink.provider == PaymentProvider.yoco,
        )
    )
    account = await session.scalar(
        select(PaymentAccount).where(
            PaymentAccount.business_id == payment.business_id,
            PaymentAccount.provider == PaymentProvider.yoco,
        )
    )
    if link is None or account is None or link.mode != account.mode:
        return None
    return decrypt_json(account.credentials)["secret_key"], link.provider_ref


@dataclass
class PaymentOption:
    payment: Payment
    refundable: Decimal
    automatic: bool  # we can ask Yoco to send the money back


async def options(session: AsyncSession, invoice: Invoice) -> list[PaymentOption]:
    existing = await for_invoice(session, invoice.business_id, invoice.id)
    return [
        PaymentOption(p, refundable(p, existing), await _yoco_checkout(session, p) is not None)
        for p in invoice.payments
    ]


# --- the credit note that goes with a refund --------------------------------------------


def credit_lines(invoice: Invoice, amount: Decimal, reason: str) -> list[LineIn]:
    """Lines worth exactly `amount` including VAT, split over the invoice's VAT rates.

    Not every amount is reachable as net + 15% rounded to the cent, so up to a few cents can
    land on a zero-rated "Rounding" line. VAT is never overstated.
    """
    if amount == invoice.total:  # the whole invoice: credit exactly what was invoiced
        return [
            LineIn(
                product_id=ln.product_id,
                description=ln.description,
                unit=ln.unit,
                qty=ln.qty,
                unit_price=ln.unit_price,
                discount_pct=ln.discount_pct,
                vat_applicable=ln.vat_rate > 0,
            )
            for ln in invoice.lines
        ]
    rates = [b for b in vat_breakdown(invoice.lines) if b.net + b.vat > 0]
    lines: list[LineIn] = []
    inputs: list[LineInput] = []
    for b in rates:
        share = amount * (b.net + b.vat) / invoice.total
        net = (share / (1 + b.rate / 100)).quantize(CENT, rounding=ROUND_DOWN)
        if net <= ZERO:
            continue
        lines.append(
            LineIn(
                description=f"Refund: {reason}"[:2000],
                unit_price=net,
                vat_applicable=b.rate > 0,
            )
        )
        inputs.append(LineInput(Decimal(1), net, ZERO, b.rate))
    short = amount - (calculate(inputs).total if inputs else ZERO)
    if short < ZERO:  # rounding went over: take it off the first line
        first = lines[0]
        lines[0] = first.model_copy(update={"unit_price": first.unit_price + short - CENT})
        inputs[0] = LineInput(Decimal(1), lines[0].unit_price, ZERO, inputs[0].vat_rate)
        short = amount - calculate(inputs).total
    if short > ZERO:
        lines.append(LineIn(description="Rounding", unit_price=short, vat_applicable=False))
    return lines


# --- creating ---------------------------------------------------------------------------


@dataclass
class RefundRequest:
    payment_id: uuid.UUID
    kind: RefundKind
    outcome: RefundOutcome
    amount: Decimal
    reason: str
    through_provider: bool = False
    for_shortfall: bool = False
    effective_on: date | None = None


async def create(
    session: AsyncSession, ctx: BusinessContext, invoice_id: uuid.UUID, req: RefundRequest
) -> Refund:
    # The invoice lock means two people can't refund the same payment at once.
    invoice = await get_invoice(session, ctx, invoice_id, lock=True)
    payment = next((p for p in invoice.payments if p.id == req.payment_id), None)
    if payment is None:
        raise DocumentError("That payment isn't on this invoice.", 422)
    left = refundable(payment, await for_invoice(session, ctx.business_id, invoice_id))
    if req.amount > left:
        raise DocumentError(
            f"At most {format_zar(left)} of this payment can be returned."
            if left > ZERO
            else "This payment was already returned in full.",
            422,
        )
    when = req.effective_on or today_sa()
    if when > today_sa() or when < payment.paid_at:
        raise DocumentError("The date must be between the payment and today.", 422)
    if req.kind is not RefundKind.refund and (
        req.outcome is not RefundOutcome.reopen or req.through_provider
    ):
        # The bank took the money back; whether they still owe it is a separate decision.
        raise DocumentError("A reversed payment always reopens the invoice.", 422)
    if req.for_shortfall:
        await _check_shortfall(session, ctx, invoice, req)
    checkout = None
    if req.through_provider:
        checkout = await _yoco_checkout(session, payment)
        if checkout is None:
            raise DocumentError(
                "This payment can't be refunded from here. Pay it back yourself, then record it.",
                422,
            )

    refund = Refund(
        id=uuid.uuid4(),
        business_id=ctx.business_id,
        payment_id=payment.id,
        invoice_id=invoice.id,
        customer_id=invoice.customer_id,
        kind=req.kind,
        outcome=req.outcome,
        status=RefundStatus.pending,
        amount=req.amount,
        reason=req.reason,
        for_shortfall=req.for_shortfall,
        provider=PaymentProvider.yoco.value if checkout else None,
        created_by=ctx.user.id,
    )
    session.add(refund)
    await session.flush()
    _audit(
        session,
        ctx,
        f"payment.{req.kind.value}_{'requested' if checkout else 'recorded'}",
        invoice,
        {"amount": str(req.amount), "refund_id": str(refund.id)},
    )
    if checkout is None:
        await _apply(session, ctx, invoice, refund, when)
        await session.commit()
        return refund
    # Saved before we call Yoco: if anything breaks in between, the request isn't forgotten.
    await session.commit()
    await _ask_yoco(session, ctx, refund, checkout)
    return refund


async def _check_shortfall(
    session: AsyncSession, ctx: BusinessContext, invoice: Invoice, req: RefundRequest
) -> None:
    notes = await deliveries.notes_for_invoice(session, ctx.business_id, invoice.id)
    shortfall = deliveries.closure_of(invoice, notes).shortfall
    if not shortfall:
        raise DocumentError("Nothing is short on this order any more.")
    value = _value(deliveries.draft_credit(invoice, shortfall), invoice)
    if req.outcome is not RefundOutcome.credit or req.amount != value:
        raise DocumentError(f"The goods not delivered are worth {format_zar(value)}.", 422)


def _value(lines: list[LineIn], invoice: Invoice) -> Decimal:
    rate = max((ln.vat_rate for ln in invoice.lines), default=ZERO)
    return calculate(
        [
            LineInput(ln.qty, ln.unit_price, ln.discount_pct, rate if ln.vat_applicable else ZERO)
            for ln in lines
        ]
    ).total


async def _ask_yoco(
    session: AsyncSession, ctx: BusinessContext, refund: Refund, checkout: tuple[str, str]
) -> None:
    key, checkout_id = checkout
    try:
        answer = await yoco.refund_checkout(
            key,
            checkout_id,
            amount=refund.amount,
            metadata={"refundId": str(refund.id)},
            idempotency_key=str(refund.id),
        )
    except yoco.YocoError as exc:
        if exc.status is not None and 400 <= exc.status < 500 and exc.status != 409:
            # A clear no. Nothing moved, so nothing changes on the invoice.
            await fail(session, refund.id, exc.message)
            raise DocumentError(f"The refund didn't go through. {exc.message}", 502) from exc
        # No clear answer: Yoco may or may not have done it. Stay pending; trying again uses the
        # same idempotency key, so the customer can't be refunded twice.
        log.warning("Yoco refund %s: no clear answer (%s)", refund.id, exc.status)
        return
    await confirm(
        session,
        ctx.business_id,
        refund.id,
        provider_refund_id=answer.get("refundId"),
        done=answer.get("status") == "succeeded",
    )


async def retry(session: AsyncSession, ctx: BusinessContext, refund_id: uuid.UUID) -> Refund:
    """Ask Yoco again about a refund that never got an answer. Safe: same idempotency key."""
    refund = await _get(session, ctx.business_id, refund_id)
    if refund.status is not RefundStatus.pending:
        raise DocumentError("This refund is already finished.")
    payment = await session.get(Payment, refund.payment_id)
    checkout = await _yoco_checkout(session, payment) if payment else None
    if checkout is None:
        raise DocumentError("Yoco isn't connected any more. Check the refund in your Yoco app.")
    await _ask_yoco(session, ctx, refund, checkout)
    return await _get(session, ctx.business_id, refund_id)


async def settle_by_hand(
    session: AsyncSession, ctx: BusinessContext, refund_id: uuid.UUID, *, done: bool
) -> Refund:
    """The owner checked in the Yoco app what happened to a pending refund."""
    refund = await _get(session, ctx.business_id, refund_id)
    if refund.status is not RefundStatus.pending:
        raise DocumentError("This refund is already finished.")
    if done:
        await confirm(session, ctx.business_id, refund_id, provider_refund_id=None, done=True)
    else:
        await fail(session, refund_id, "Marked as not done after checking with Yoco")
    return await _get(session, ctx.business_id, refund_id)


async def _get(
    session: AsyncSession, business_id: uuid.UUID, refund_id: uuid.UUID, *, lock: bool = False
) -> Refund:
    stmt = (
        select(Refund)
        .where(Refund.id == refund_id, Refund.business_id == business_id)
        .execution_options(populate_existing=True)
    )
    refund = await session.scalar(stmt.with_for_update() if lock else stmt)
    if refund is None:
        raise NotFoundError
    return refund


# --- the money has moved ----------------------------------------------------------------


async def _context(session: AsyncSession, refund: Refund) -> BusinessContext:
    """A webhook has no signed-in user: act as whoever asked for the refund, else the owner."""
    members = list(
        (
            await session.execute(
                select(Membership)
                .options(selectinload(Membership.user), selectinload(Membership.business))
                .where(Membership.business_id == refund.business_id)
            )
        ).scalars()
    )
    asked = next((m for m in members if m.user_id == refund.created_by), None)
    m = asked or next(m for m in members if m.role is MembershipRole.owner)
    return BusinessContext(user=m.user, business=m.business, membership=m)


async def confirm(
    session: AsyncSession,
    business_id: uuid.UUID,
    refund_id: uuid.UUID,
    *,
    provider_refund_id: str | None,
    done: bool,
) -> bool:
    """Note the provider's id and, when it succeeded, update the invoice. Idempotent."""
    refund = await _get(session, business_id, refund_id)
    ctx = await _context(session, refund)
    # Same lock order as create(): invoice first, then the refund row.
    invoice = await get_invoice(session, ctx, refund.invoice_id, lock=True, fresh=True)
    refund = await _get(session, business_id, refund_id, lock=True)
    if refund.status is RefundStatus.succeeded:
        await session.rollback()
        return False
    if provider_refund_id:
        refund.provider_refund_id = provider_refund_id
    if done and invoice.amount_paid < refund.amount:
        # Already returned another way after this one was marked as failed: never twice.
        log.error("Refund %s was confirmed, but that money was already returned", refund.id)
        await session.rollback()
        return False
    if done:
        await _apply(session, ctx, invoice, refund, today_sa())
    await session.commit()
    if done:
        await _tell_customer(session, refund)
    return done


async def fail(session: AsyncSession, refund_id: uuid.UUID, why: str) -> None:
    refund = await session.scalar(
        select(Refund)
        .where(Refund.id == refund_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if refund is None or refund.status is not RefundStatus.pending:
        await session.rollback()
        return
    refund.status = RefundStatus.failed
    refund.failure_reason = why[:300]
    refund.settled_at = datetime.now(UTC)
    await session.commit()


async def _apply(
    session: AsyncSession, ctx: BusinessContext, invoice: Invoice, refund: Refund, when: date
) -> None:
    """Take the money off the invoice; credit it if they no longer owe it. Caller commits."""
    refund.status = RefundStatus.succeeded
    refund.failure_reason = None
    refund.effective_on = when
    refund.settled_at = datetime.now(UTC)
    invoice.amount_paid -= refund.amount
    settle(invoice)
    if refund.outcome is RefundOutcome.credit:
        lines = None
        if refund.for_shortfall:
            notes = await deliveries.notes_for_invoice(session, ctx.business_id, invoice.id)
            shortfall = deliveries.closure_of(invoice, notes).shortfall
            drafted = deliveries.draft_credit(invoice, shortfall)
            # Still the same shortfall as when the refund was asked for?
            if drafted and _value(drafted, invoice) == refund.amount:
                deliveries.settle_shortfall(notes, shortfall)
                lines = drafted
        cn = await credit_notes.add_credit_note(
            session,
            ctx,
            invoice,
            CreditNoteIn(
                reason=f"Refund: {refund.reason}"[:500],
                lines=lines or credit_lines(invoice, refund.amount, refund.reason),
            ),
        )
        refund.credit_note_id = cn.id
    _audit(
        session,
        ctx,
        f"payment.{refund.kind.value}_done",
        invoice,
        {"amount": str(refund.amount), "outcome": refund.outcome.value},
    )
    await session.flush()


async def _tell_customer(session: AsyncSession, refund: Refund) -> None:
    """Let them know on WhatsApp when we may. The refund stands either way."""
    from app.services import whatsapp

    message_id = await whatsapp.queue_refund_notice(session, refund)
    if message_id:
        await whatsapp.dispatch(message_id)


# --- Yoco webhook -----------------------------------------------------------------------


async def handle_yoco(
    session: AsyncSession, business_id: uuid.UUID, kind: str, payload: dict[str, Any]
) -> str:
    """refund.succeeded / refund.failed. The signature was already checked."""
    metadata = payload.get("metadata") or {}
    refund: Refund | None = None
    try:
        refund = await session.scalar(
            select(Refund).where(
                Refund.id == uuid.UUID(str(metadata.get("refundId"))),
                Refund.business_id == business_id,
            )
        )
    except ValueError:
        pass
    provider_id = str(payload.get("id") or "")
    if refund is None and provider_id:
        refund = await session.scalar(
            select(Refund).where(
                Refund.provider_refund_id == provider_id, Refund.business_id == business_id
            )
        )
    if refund is None:
        # Probably refunded in the Yoco app itself: we can't tell which invoice it belongs to.
        log.warning("Yoco refund we didn't ask for, business %s", business_id)
        return "unknown_refund"
    cents = payload.get("amount")
    if cents is not None and int(cents) != yoco.to_cents(refund.amount):
        log.error("Yoco refund %s: amount doesn't match", refund.id)
        return "amount_mismatch"
    if kind == "refund.failed":
        await fail(session, refund.id, str(payload.get("failureReason") or "Yoco declined it"))
        return "refund_failed"
    changed = await confirm(session, business_id, refund.id, provider_refund_id=None, done=True)
    return "refunded" if changed else "noted"
