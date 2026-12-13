"""Refunds, chargebacks, bank reversals and the evidence pack. Owner and admin only: these give
money back or change what a customer owes."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Self

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.api.v1._documents import errors
from app.core.deps import BusinessAdmin, CurrentBusiness, SessionDep
from app.models import RefundKind, RefundOutcome, RefundStatus
from app.schemas.common import Money
from app.services import evidence
from app.services import refunds as svc
from app.services.documents import get_invoice

router = APIRouter(tags=["refunds"])


class RefundOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    payment_id: uuid.UUID
    kind: RefundKind
    outcome: RefundOutcome
    status: RefundStatus
    amount: Money
    reason: str
    provider: str | None
    failure_reason: str | None
    effective_on: date | None
    credit_note_id: uuid.UUID | None
    created_at: datetime


class PaymentOptionOut(BaseModel):
    payment_id: uuid.UUID
    refundable: Money
    automatic: bool


class RefundsOut(BaseModel):
    refunds: list[RefundOut]
    payments: list[PaymentOptionOut]


class RefundIn(BaseModel):
    payment_id: uuid.UUID
    kind: RefundKind = RefundKind.refund
    outcome: RefundOutcome
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=400)]
    through_provider: bool = False  # ask Yoco to send it back, instead of recording it
    for_shortfall: bool = False
    effective_on: date | None = None

    @model_validator(mode="after")
    def _date_only_when_recorded(self) -> Self:
        if self.through_provider and self.effective_on:
            raise ValueError("Yoco decides the date of a refund made from here")
        return self


class SettleIn(BaseModel):
    done: bool


@router.get("/invoices/{invoice_id}/refunds", response_model=RefundsOut)
async def list_refunds(
    invoice_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep
) -> RefundsOut:
    async with errors("Invoice"):
        invoice = await get_invoice(session, ctx, invoice_id)
        return RefundsOut(
            refunds=[
                RefundOut.model_validate(r)
                for r in await svc.for_invoice(session, ctx.business_id, invoice_id)
            ],
            payments=[
                PaymentOptionOut(
                    payment_id=o.payment.id, refundable=o.refundable, automatic=o.automatic
                )
                for o in await svc.options(session, invoice)
            ],
        )


@router.post("/invoices/{invoice_id}/refunds", response_model=RefundOut, status_code=201)
async def create(
    invoice_id: uuid.UUID, data: RefundIn, ctx: BusinessAdmin, session: SessionDep
) -> RefundOut:
    async with errors("Invoice"):
        refund = await svc.create(session, ctx, invoice_id, svc.RefundRequest(**data.model_dump()))
        await session.refresh(refund)
        return RefundOut.model_validate(refund)


@router.post("/refunds/{refund_id}/retry", response_model=RefundOut)
async def retry(refund_id: uuid.UUID, ctx: BusinessAdmin, session: SessionDep) -> RefundOut:
    async with errors("Refund"):
        return RefundOut.model_validate(await svc.retry(session, ctx, refund_id))


@router.post("/refunds/{refund_id}/settle", response_model=RefundOut)
async def settle(
    refund_id: uuid.UUID, data: SettleIn, ctx: BusinessAdmin, session: SessionDep
) -> RefundOut:
    """After checking a pending refund in the Yoco app: did it go through?"""
    async with errors("Refund"):
        return RefundOut.model_validate(
            await svc.settle_by_hand(session, ctx, refund_id, done=data.done)
        )


@router.get("/invoices/{invoice_id}/evidence")
async def evidence_pack(invoice_id: uuid.UUID, ctx: BusinessAdmin, session: SessionDep) -> Response:
    async with errors("Invoice"):
        data, name = await evidence.build(session, ctx, invoice_id)
        return Response(
            data,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{name}"',
                "Cache-Control": "private, no-store",
            },
        )
