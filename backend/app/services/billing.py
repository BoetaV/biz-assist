"""Biz-Assist subscriptions, collected with PayFast recurring billing on the platform's account.

Flow: the owner picks a plan -> we hand the browser a signed PayFast subscription form ->
PayFast charges the card monthly and POSTs an ITN for every charge (and for a cancellation) to
/api/v1/webhooks/payfast-billing -> each COMPLETE charge pays the plan up for one more month.
"""

import logging
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import BusinessContext
from app.integrations import payfast
from app.models import BillingEvent, Business
from app.schemas.billing import BillingOut, CheckoutOut, PlanOut, UsageOut
from app.services import audit, plans
from app.services.plans import PAID_PLANS, PLANS, PlanId, Quota

log = logging.getLogger(__name__)


class BillingError(Exception):
    def __init__(self, message: str, status_code: int = 409) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def add_month(dt: datetime) -> datetime:
    """Same day next month in Johannesburg, clamped to the month's last day (31 Jan -> 28 Feb)."""
    local = dt.astimezone(plans.SA_TZ)
    year, month = (local.year + 1, 1) if local.month == 12 else (local.year, local.month + 1)
    for day in (local.day, 30, 29, 28):
        try:
            return local.replace(year=year, month=month, day=day).astimezone(dt.tzinfo)
        except ValueError:
            continue
    raise AssertionError("unreachable")


def plan_out(plan: plans.Plan) -> PlanOut:
    return PlanOut(
        id=plan.id.value,
        name=plan.name,
        price=plan.price,
        tagline=plan.tagline,
        documents=plan.documents,
        ai=plan.ai,
        whatsapp=plan.whatsapp,
        auto_reminders=plan.auto_reminders,
        seats=plan.seats,
        bank_import=plan.bank_import,
        highlights=list(plan.highlights),
    )


async def overview(session: AsyncSession, business: Business) -> BillingOut:
    now = plans.now_utc()
    plan, state = plans.plan_state(business, now)
    quotas: tuple[Quota, ...] = ("documents", "ai", "whatsapp")
    usage = [
        UsageOut(
            quota=q,
            label=plans.QUOTA_LABELS[q],
            used=await plans.usage(session, business.id, q, now),
            limit=plan.limit(q),
        )
        for q in quotas
    ]
    return BillingOut(
        plan=plan_out(plan),
        state=state,
        paid_plan=business.plan if business.plan in PAID_PLANS else None,
        renews_at=business.plan_renews_at if business.plan in PAID_PLANS else None,
        trial_ends_at=business.trial_ends_at if state == "trial" else None,
        usage_resets_at=plans.next_month_start(now),
        usage=usage,
        plans=[plan_out(p) for p in PLANS.values()],
        billing_enabled=get_settings().billing_enabled,
    )


def _require_enabled() -> None:
    if not get_settings().billing_enabled:
        raise BillingError("Online subscriptions aren't switched on yet. Please contact us.", 503)


def checkout(ctx: BusinessContext, plan_id: PlanId) -> CheckoutOut:
    """The signed PayFast form that starts a monthly subscription to `plan_id`."""
    _require_enabled()
    if plan_id not in PAID_PLANS:
        raise BillingError("Choose Starter or Pro.", 422)
    business = ctx.business
    _, state = plans.plan_state(business)
    if business.plan == plan_id and state in ("active", "past_due"):
        raise BillingError(f"You're already on the {PLANS[plan_id].name} plan.")

    s = get_settings()
    plan = PLANS[plan_id]
    amount = payfast.amount_str(plan.price)
    back = f"{s.frontend_url.rstrip('/')}/settings/billing"
    name_parts = (ctx.user.name or "").split(maxsplit=1)
    fields = {
        "merchant_id": s.payfast_merchant_id,
        "merchant_key": s.payfast_merchant_key,
        "return_url": f"{back}?checkout=success",
        "cancel_url": f"{back}?checkout=cancelled",
        "notify_url": f"{s.public_api_base}/api/v1/webhooks/payfast-billing",
        "name_first": name_parts[0] if name_parts else "",
        "name_last": name_parts[1] if len(name_parts) > 1 else "",
        "email_address": ctx.user.email,
        "m_payment_id": f"{business.id}:{plan_id.value}:{uuid.uuid4().hex[:8]}",
        "amount": amount,
        "item_name": f"Biz-Assist {plan.name} plan (monthly)",
        "custom_str1": str(business.id),
        "custom_str2": plan_id.value,
        "subscription_type": payfast.SUBSCRIPTION,
        "recurring_amount": amount,
        "frequency": payfast.MONTHLY,
        "cycles": "0",
    }
    fields = {k: v for k, v in fields.items() if v}
    fields["signature"] = payfast.form_signature(fields, s.payfast_passphrase)
    return CheckoutOut(action=payfast.process_url(s.billing_sandbox), fields=fields)


async def _cancel_token(token: str) -> None:
    s = get_settings()
    await payfast.cancel_subscription(
        token,
        merchant_id=s.payfast_merchant_id,
        passphrase=s.payfast_passphrase,
        sandbox=s.billing_sandbox,
    )


async def cancel(session: AsyncSession, ctx: BusinessContext) -> Business:
    """Stop renewing. The plan stays in force until the end of the month already paid for."""
    _require_enabled()
    business = ctx.business
    if business.plan not in PAID_PLANS or not business.billing_token:
        raise BillingError("There's no subscription to cancel.")
    if business.plan_status == "cancelled":
        raise BillingError("Your subscription is already cancelled.")
    try:
        await _cancel_token(business.billing_token)
    except payfast.PayFastError as exc:
        raise BillingError(exc.message, 502) from exc
    business.plan_status = "cancelled"
    audit.record(
        session,
        action="billing.cancelled",
        entity_type="business",
        entity_id=business.id,
        business_id=business.id,
        user_id=ctx.user.id,
        data={"plan": business.plan},
    )
    await session.commit()
    await session.refresh(business)
    return business


async def handle_itn(session: AsyncSession, pairs: list[tuple[str, str]]) -> str:
    """Apply one PayFast subscription notification. Raises BillingError for a bad request."""
    s = get_settings()
    if not s.billing_enabled:
        raise BillingError("Billing not configured", 404)
    data = dict(pairs)
    if not payfast.itn_signature_valid(pairs, s.payfast_passphrase):
        raise BillingError("Invalid signature", 401)
    if data.get("merchant_id") != s.payfast_merchant_id:
        raise BillingError("Wrong merchant", 401)
    try:
        business_id = uuid.UUID(data.get("custom_str1", ""))
        plan_id = PlanId(data.get("custom_str2", ""))
    except ValueError:
        return "unknown_subscription"
    if plan_id not in PAID_PLANS:
        return "unknown_subscription"
    business = await session.get(Business, business_id, with_for_update=True)
    if business is None:
        return "unknown_subscription"

    status = data.get("payment_status", "")
    token = data.get("token") or None
    amount: Decimal | None = None
    if status == "COMPLETE":
        try:
            amount = Decimal(data.get("amount_gross", ""))
        except ArithmeticError:
            raise BillingError("Bad amount", 400) from None
        if abs(amount - PLANS[plan_id].price) > Decimal("0.01"):
            log.warning(
                "Subscription charge %s for %s doesn't match %s", amount, business_id, plan_id
            )
            raise BillingError("Amount mismatch", 400)
    # Last: ask PayFast itself whether it sent this notification.
    try:
        confirmed = await payfast.confirm_with_payfast(pairs, s.billing_sandbox)
    except payfast.PayFastError as exc:
        raise BillingError(exc.message, 503) from exc  # non-2xx: PayFast will retry
    if not confirmed:
        raise BillingError("PayFast didn't confirm this notification", 401)

    event_key = data.get("pf_payment_id") or f"{status.lower()}:{token}"
    existing = await session.scalar(
        select(BillingEvent.id).where(BillingEvent.pf_payment_id == event_key)
    )
    if existing is not None:
        return "duplicate"
    session.add(
        BillingEvent(
            business_id=business.id,
            pf_payment_id=event_key,
            plan=plan_id.value,
            status=status or "unknown",
            amount=amount,
            token=token,
            data=data,
        )
    )

    result = f"status_{status.lower() or 'unknown'}"
    old_token: str | None = None
    if status == "COMPLETE":
        now = plans.now_utc()
        same_subscription = token is not None and token == business.billing_token
        base = now
        if same_subscription and business.plan_renews_at is not None:
            base = max(now, plans.aware(business.plan_renews_at))
        if not same_subscription and business.billing_token and business.plan_status == "active":
            old_token = business.billing_token  # switched plans: stop the previous debit
        business.plan = plan_id.value
        business.plan_status = "active"
        business.billing_token = token
        business.plan_renews_at = add_month(base)
        result = "renewed" if same_subscription else "subscribed"
    elif status == "CANCELLED" and token and token == business.billing_token:
        business.plan_status = "cancelled"
        result = "cancelled"

    audit.record(
        session,
        action=f"billing.{result}",
        entity_type="business",
        entity_id=business.id,
        business_id=business.id,
        data={"plan": plan_id.value, "pf_payment_id": event_key, "amount": str(amount or "")},
    )
    try:
        await session.commit()
    except IntegrityError:  # the same notification, processed concurrently
        await session.rollback()
        return "duplicate"

    if old_token:
        try:
            await _cancel_token(old_token)
        except payfast.PayFastError:
            log.exception("Couldn't cancel the previous subscription for %s", business.id)
    return result
