from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.core.deps import BusinessContext, CurrentBusiness, SessionDep, require_role
from app.models import MembershipRole
from app.schemas.billing import BillingOut, CheckoutIn, CheckoutOut, PlanOut
from app.services import billing as svc
from app.services.plans import PLANS

router = APIRouter(tags=["billing"])

BusinessOwner = Annotated[BusinessContext, Depends(require_role(MembershipRole.owner))]


@router.get("/plans", response_model=list[PlanOut])
async def list_plans() -> list[PlanOut]:
    """Public: the price list."""
    return [svc.plan_out(p) for p in PLANS.values()]


@router.get("/billing", response_model=BillingOut)
async def get_billing(ctx: CurrentBusiness, session: SessionDep) -> BillingOut:
    return await svc.overview(session, ctx.business)


@router.post("/billing/checkout", response_model=CheckoutOut)
async def checkout(data: CheckoutIn, ctx: BusinessOwner) -> CheckoutOut:
    try:
        return svc.checkout(ctx, data.plan)
    except svc.BillingError as exc:
        raise HTTPException(exc.status_code, exc.message) from None


@router.post("/billing/cancel", response_model=BillingOut)
async def cancel(session: SessionDep, ctx: BusinessOwner) -> BillingOut:
    try:
        business = await svc.cancel(session, ctx)
    except svc.BillingError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    return await svc.overview(session, business)
