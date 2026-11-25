from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel

from app.core.deps import BusinessContext, SessionDep, require_role
from app.models import MembershipRole
from app.schemas.common import Money
from app.services import accounting as svc

router = APIRouter(prefix="/accounting", tags=["accounting"])

Books = Annotated[
    BusinessContext,
    Depends(require_role(MembershipRole.owner, MembershipRole.admin, MembershipRole.accountant)),
]
MAX_DAYS = 366


class RateOut(BaseModel):
    rate: Decimal
    net: Money
    vat: Money
    gross: Money


class VatSummaryOut(BaseModel):
    start: date
    end: date
    vat_registered: bool
    supplies: list[RateOut]
    credits: list[RateOut]
    standard_rated_net: Money
    zero_rated_net: Money
    output_vat: Money
    invoice_count: int
    credit_note_count: int


def _period(start: date, end: date) -> None:
    if end < start:
        raise HTTPException(422, "The end date is before the start date.")
    if (end - start).days > MAX_DAYS:
        raise HTTPException(422, "Choose a period of a year or less.")


def _rows(rows: list[svc.RateTotal]) -> list[RateOut]:
    return [RateOut(rate=r.rate, net=r.net, vat=r.vat, gross=r.gross) for r in rows]


@router.get("/vat", response_model=VatSummaryOut)
async def vat(
    start: Annotated[date, Query()], end: Annotated[date, Query()], ctx: Books, session: SessionDep
) -> VatSummaryOut:
    _period(start, end)
    s = await svc.vat_summary(session, ctx.business, start, end)
    return VatSummaryOut(
        start=s.start,
        end=s.end,
        vat_registered=s.vat_registered,
        supplies=_rows(s.supplies),
        credits=_rows(s.credits),
        standard_rated_net=s.standard_net,
        zero_rated_net=s.zero_rated_net,
        output_vat=s.output_vat,
        invoice_count=s.invoice_count,
        credit_note_count=s.credit_note_count,
    )


@router.get("/export/{kind}")
async def export(
    kind: svc.ExportKind,
    start: Annotated[date, Query()],
    end: Annotated[date, Query()],
    ctx: Books,
    session: SessionDep,
) -> Response:
    _period(start, end)
    body = await svc.export(session, ctx.business_id, kind, start, end)
    name = kind if kind == "customers" else f"{kind}_{start.isoformat()}_{end.isoformat()}"
    return Response(
        content=body.encode(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'},
    )
