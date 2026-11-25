"""Pricing plans (Free / Starter / Pro): what each includes, and the checks that enforce it.

Limits apply where the value is delivered, never to the owner's existing data:
- documents: quotes and invoices *issued* (numbered) per calendar month; drafts are unlimited.
- ai: AI Writer generations and quote-from-text per month (the monthly report narrative is free).
- whatsapp: messages to customers sent through the WhatsApp Business API per month.
  Click-to-chat links (open WhatsApp on the owner's phone) are always unlimited.
- auto_reminders: WhatsApp reminders sent automatically by the daily job.

A new business gets a TRIAL_DAYS trial of Pro. A paid plan stays in force until
`plan_renews_at` (+ GRACE for a late debit order); after that the business drops to Free.

Keep the catalogue in step with frontend/lib/plans.ts (landing page pricing).
"""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AiUsage, Business, Invoice, Quote, WaDirection, WaStatus, WhatsAppMessage

SA_TZ = ZoneInfo("Africa/Johannesburg")
TRIAL_DAYS = 14
GRACE = timedelta(days=3)

Quota = Literal["documents", "ai", "whatsapp"]


class PlanId(StrEnum):
    free = "free"
    starter = "starter"
    pro = "pro"


@dataclass(frozen=True, slots=True)
class Plan:
    id: PlanId
    name: str
    price: Decimal  # ZAR per month, VAT inclusive
    tagline: str
    documents: int | None  # None = unlimited
    ai: int | None
    whatsapp: int | None
    auto_reminders: bool
    seats: int  # people who can sign in to the business (accountants are free)
    bank_import: bool  # match bank statement deposits to invoices
    highlights: tuple[str, ...] = field(default=())

    def limit(self, quota: Quota) -> int | None:
        limit: int | None = getattr(self, quota)
        return limit


PLANS: dict[PlanId, Plan] = {
    PlanId.free: Plan(
        id=PlanId.free,
        name="Free",
        price=Decimal("0.00"),
        tagline="For getting started",
        documents=10,
        ai=5,
        whatsapp=0,
        auto_reminders=False,
        seats=1,
        bank_import=False,
        highlights=(
            "10 quotes or invoices a month",
            "Unlimited customers and products",
            "Send on WhatsApp from your phone",
            "Online Pay now links",
            "Monthly business report",
        ),
    ),
    PlanId.starter: Plan(
        id=PlanId.starter,
        name="Starter",
        price=Decimal("149.00"),
        tagline="For a growing small business",
        documents=None,
        ai=50,
        whatsapp=200,
        auto_reminders=True,
        seats=3,
        bank_import=True,
        highlights=(
            "Unlimited quotes and invoices",
            "50 AI-written documents a month",
            "200 WhatsApp messages from Biz-Assist",
            "Automatic payment reminders",
            "Up to 3 team members",
            "Bank statement matching",
        ),
    ),
    PlanId.pro: Plan(
        id=PlanId.pro,
        name="Pro",
        price=Decimal("299.00"),
        tagline="For busy teams that live on WhatsApp",
        documents=None,
        ai=300,
        whatsapp=1000,
        auto_reminders=True,
        seats=10,
        bank_import=True,
        highlights=(
            "Unlimited quotes and invoices",
            "300 AI-written documents a month",
            "1 000 WhatsApp messages from Biz-Assist",
            "Automatic payment reminders",
            "Up to 10 team members, priority support",
            "Bank statement matching",
        ),
    ),
}
PAID_PLANS = (PlanId.starter, PlanId.pro)
TRIAL_PLAN = PlanId.pro

QUOTA_LABELS: dict[Quota, str] = {
    "documents": "quotes and invoices",
    "ai": "AI documents",
    "whatsapp": "WhatsApp messages",
}


class PlanLimitError(Exception):
    """The business's plan doesn't include this, or this month's allowance is used up."""

    def __init__(self, message: str, quota: str) -> None:
        super().__init__(message)
        self.message = message
        self.quota = quota


def aware(dt: datetime) -> datetime:
    # SQLite (tests) hands back naive datetimes; Postgres returns aware ones.
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def now_utc() -> datetime:
    return datetime.now(UTC)


PlanState = Literal["trial", "active", "cancelled", "past_due", "free"]


def plan_state(business: Business, now: datetime | None = None) -> tuple[Plan, PlanState]:
    """The plan in force right now, and why."""
    now = now or now_utc()
    if business.plan in PAID_PLANS and business.plan_renews_at is not None:
        renews = aware(business.plan_renews_at)
        if now <= renews + GRACE:
            plan = PLANS[PlanId(business.plan)]
            if business.plan_status == "cancelled":
                return plan, "cancelled"
            return plan, ("active" if now <= renews else "past_due")
    if business.trial_ends_at is not None and now < aware(business.trial_ends_at):
        return PLANS[TRIAL_PLAN], "trial"
    return PLANS[PlanId.free], "free"


def effective_plan(business: Business, now: datetime | None = None) -> Plan:
    return plan_state(business, now)[0]


def month_start(now: datetime | None = None) -> datetime:
    """Start of the current calendar month in Johannesburg, as a UTC instant."""
    local = (now or now_utc()).astimezone(SA_TZ)
    start = local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(UTC)


def next_month_start(now: datetime | None = None) -> datetime:
    local = (now or now_utc()).astimezone(SA_TZ)
    year, month = (local.year + 1, 1) if local.month == 12 else (local.year, local.month + 1)
    return local.replace(
        year=year, month=month, day=1, hour=0, minute=0, second=0, microsecond=0
    ).astimezone(UTC)


async def usage(
    session: AsyncSession, business_id: uuid.UUID, quota: Quota, now: datetime | None = None
) -> int:
    since = month_start(now)
    if quota == "documents":
        quotes = await session.scalar(
            select(func.count())
            .select_from(Quote)
            .where(Quote.business_id == business_id, Quote.sent_at >= since)
        )
        invoices = await session.scalar(
            select(func.count())
            .select_from(Invoice)
            .where(Invoice.business_id == business_id, Invoice.sent_at >= since)
        )
        return int(quotes or 0) + int(invoices or 0)
    if quota == "ai":
        count = await session.scalar(
            select(func.count())
            .select_from(AiUsage)
            .where(
                AiUsage.business_id == business_id,
                AiUsage.created_at >= since,
                AiUsage.feature != "monthly_narrative",
            )
        )
        return int(count or 0)
    # whatsapp: messages to customers through the Cloud API; failed ones don't count, and
    # neither do the owner's own monthly report messages (no customer).
    count = await session.scalar(
        select(func.count())
        .select_from(WhatsAppMessage)
        .where(
            WhatsAppMessage.business_id == business_id,
            WhatsAppMessage.direction == WaDirection.outbound,
            WhatsAppMessage.customer_id.is_not(None),
            WhatsAppMessage.status != WaStatus.failed,
            WhatsAppMessage.created_at >= since,
            # STOP / START confirmations are a legal duty, never charged to the plan.
            or_(WhatsAppMessage.doc_type.is_(None), WhatsAppMessage.doc_type != "consent"),
        )
    )
    return int(count or 0)


async def check_quota(
    session: AsyncSession, business: Business, quota: Quota, now: datetime | None = None
) -> None:
    """Raise PlanLimitError if one more use of `quota` would go over the plan's allowance."""
    plan = effective_plan(business, now)
    limit = plan.limit(quota)
    if limit is None:
        return
    label = QUOTA_LABELS[quota]
    if limit == 0:
        if quota == "whatsapp":
            raise PlanLimitError(
                "Sending through Biz-Assist's WhatsApp number is part of the Starter and Pro "
                "plans. You can still send from your own phone with the WhatsApp link.",
                quota,
            )
        raise PlanLimitError(
            f"{label.capitalize()} aren't included in the {plan.name} plan.", quota
        )
    if await usage(session, business.id, quota, now) >= limit:
        raise PlanLimitError(
            f"You've used all {limit} {label} in your {plan.name} plan this month. "
            "Upgrade for more, or wait until the 1st.",
            quota,
        )


def check_bank_import(business: Business, now: datetime | None = None) -> None:
    plan = effective_plan(business, now)
    if not plan.bank_import:
        raise PlanLimitError(
            f"Bank statement matching is part of the Starter and Pro plans, not {plan.name}.",
            "bank_import",
        )


def check_auto_reminders(business: Business, now: datetime | None = None) -> None:
    plan = effective_plan(business, now)
    if not plan.auto_reminders:
        raise PlanLimitError(
            f"Automatic reminders are part of the Starter and Pro plans, not {plan.name}.",
            "auto_reminders",
        )
