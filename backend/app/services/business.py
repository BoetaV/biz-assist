from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.deps import BusinessContext
from app.models import Business, Membership, MembershipRole, User
from app.schemas.business import (
    BusinessCreate,
    BusinessSummary,
    BusinessUpdate,
    check_vat_consistency,
)
from app.services import audit, plans

_REQUIRED_FIELDS = frozenset(
    {
        "name",
        "vat_registered",
        "brand_color",
        "invoice_prefix",
        "quote_prefix",
        "credit_note_prefix",
        "payment_terms_days",
        "wa_auto_reminders",
        "wa_monthly_report",
    }
)


async def create_business(session: AsyncSession, user: User, data: BusinessCreate) -> Business:
    values = data.model_dump(exclude={"bank_details"})
    business = Business(
        **values,
        bank_details=data.bank_details.model_dump() if data.bank_details else None,
        trial_ends_at=plans.now_utc() + timedelta(days=plans.TRIAL_DAYS),
    )
    session.add(business)
    await session.flush()
    session.add(Membership(user_id=user.id, business_id=business.id, role=MembershipRole.owner))
    audit.record(
        session,
        action="business.created",
        entity_type="business",
        entity_id=business.id,
        business_id=business.id,
        user_id=user.id,
    )
    await session.commit()
    await session.refresh(business)
    return business


async def update_business(
    session: AsyncSession, ctx: BusinessContext, data: BusinessUpdate
) -> Business:
    business = ctx.business
    changes = {
        k: v
        for k, v in data.model_dump(exclude_unset=True).items()
        # An explicit null can clear optional fields but never required ones.
        if v is not None or k not in _REQUIRED_FIELDS
    }

    if changes.get("vat_no") == "":
        changes["vat_no"] = None
    check_vat_consistency(
        changes.get("vat_registered", business.vat_registered),
        changes.get("vat_no", business.vat_no),
    )
    if changes.get("wa_auto_reminders") and not business.wa_auto_reminders:
        plans.check_auto_reminders(business)
    for field, value in changes.items():
        setattr(business, field, value)

    audit.record(
        session,
        action="business.updated",
        entity_type="business",
        entity_id=business.id,
        business_id=business.id,
        user_id=ctx.user.id,
        data={"fields": sorted(changes)},
    )
    await session.commit()
    await session.refresh(business)
    return business


async def set_logo(session: AsyncSession, ctx: BusinessContext, url: str) -> Business:
    ctx.business.logo_url = url
    audit.record(
        session,
        action="business.logo_updated",
        entity_type="business",
        entity_id=ctx.business.id,
        business_id=ctx.business.id,
        user_id=ctx.user.id,
    )
    await session.commit()
    await session.refresh(ctx.business)
    return ctx.business


async def list_user_businesses(session: AsyncSession, user: User) -> list[BusinessSummary]:
    rows = (
        await session.execute(
            select(Membership)
            .options(selectinload(Membership.business))
            .where(Membership.user_id == user.id)
            .order_by(Membership.created_at)
        )
    ).scalars()
    return [
        BusinessSummary(
            id=m.business.id, name=m.business.name, logo_url=m.business.logo_url, role=m.role
        )
        for m in rows
    ]
