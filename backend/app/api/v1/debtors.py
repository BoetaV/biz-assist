import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status
from fastapi.responses import HTMLResponse

from app.api.v1._documents import errors, html_response, pdf_response
from app.core.deps import BusinessAdmin, BusinessContext, CurrentBusiness, SessionDep
from app.models import Invoice, ReminderStatus
from app.schemas.debtors import (
    AgeingOut,
    AgeingReportOut,
    CustomerAgeingOut,
    ReminderOut,
    ReminderRuleOut,
    ReminderRulesIn,
    StatementLineOut,
    StatementOut,
)
from app.services import customers as customer_service
from app.services import debtors as svc
from app.services import documents as docs
from app.services import reminders as reminder_svc
from app.services.debtors import Ageing, Statement
from app.services.rendering import render_statement_html, render_statement_pdf

router = APIRouter(tags=["debtors"])


def _ageing(a: Ageing) -> AgeingOut:
    return AgeingOut(
        current=a.current,
        d30=a.d30,
        d60=a.d60,
        d90=a.d90,
        d120=a.d120,
        total=a.total,
        overdue=a.overdue,
    )


@router.get("/debtors/ageing", response_model=AgeingReportOut)
async def ageing(
    ctx: CurrentBusiness, session: SessionDep, as_of: date | None = None
) -> AgeingReportOut:
    as_of = as_of or docs.today_sa()
    totals, rows = await svc.ageing_report(session, ctx, as_of)
    return AgeingReportOut(
        as_of=as_of,
        totals=_ageing(totals),
        customers=[
            CustomerAgeingOut(
                customer_id=r.customer_id,
                name=r.name,
                phone_whatsapp=r.phone_whatsapp,
                whatsapp_opt_in=r.whatsapp_opt_in,
                email=r.email,
                invoices=r.invoices,
                oldest_due=r.oldest_due,
                days_overdue=max(0, (as_of - r.oldest_due).days),
                ageing=_ageing(r.ageing),
            )
            for r in rows
        ],
    )


async def _statement(
    ctx: BusinessContext,
    session: SessionDep,
    customer_id: uuid.UUID,
    start: date | None,
    end: date | None,
) -> tuple[object, Statement]:
    try:
        customer = await customer_service.get_customer(session, ctx, customer_id)
    except customer_service.CustomerNotFoundError:
        raise HTTPException(404, "Customer not found") from None
    d_start, d_end = svc.default_period(docs.today_sa())
    start, end = start or d_start, end or d_end
    if start > end:
        raise HTTPException(422, "The start date must be before the end date")
    return customer, await svc.customer_statement(session, ctx, customer, start, end)


@router.get("/customers/{customer_id}/statement", response_model=StatementOut)
async def statement(
    customer_id: uuid.UUID,
    ctx: CurrentBusiness,
    session: SessionDep,
    start: date | None = None,
    end: date | None = None,
) -> StatementOut:
    _, st = await _statement(ctx, session, customer_id, start, end)
    return StatementOut(
        customer_id=customer_id,
        start=st.start,
        end=st.end,
        opening_balance=st.opening_balance,
        closing_balance=st.closing_balance,
        lines=[StatementLineOut(**vars(ln)) for ln in st.lines],
        ageing=_ageing(st.ageing),
    )


@router.get("/customers/{customer_id}/statement/html", response_class=HTMLResponse)
async def statement_html(
    customer_id: uuid.UUID,
    ctx: CurrentBusiness,
    session: SessionDep,
    start: date | None = None,
    end: date | None = None,
) -> HTMLResponse:
    customer, st = await _statement(ctx, session, customer_id, start, end)
    return html_response(render_statement_html(ctx.business, customer, st))


@router.get("/customers/{customer_id}/statement/pdf")
async def statement_pdf(
    customer_id: uuid.UUID,
    ctx: CurrentBusiness,
    session: SessionDep,
    start: date | None = None,
    end: date | None = None,
    download: bool = True,
) -> Response:
    customer, st = await _statement(ctx, session, customer_id, start, end)
    pdf = await render_statement_pdf(ctx.business, customer, st)
    name = "".join(ch for ch in getattr(customer, "name", "customer") if ch.isalnum())[:40]
    return pdf_response(pdf, f"Statement-{name}-{st.end.isoformat()}.pdf", download=download)


# --- reminders ------------------------------------------------------------------------


def _reminder_out(r: object, inv: Invoice, today: date) -> ReminderOut:
    from app.models import Reminder

    assert isinstance(r, Reminder)  # noqa: S101
    c = inv.customer
    return ReminderOut(
        id=r.id,
        invoice_id=inv.id,
        invoice_number=inv.number or "",
        customer_id=c.id,
        customer_name=c.name,
        phone_whatsapp=c.phone_whatsapp,
        email=c.email,
        balance=inv.balance,
        days_overdue=max(0, (today - inv.due_date).days),
        channel=r.channel,
        tone=r.tone,
        status=r.status,
        message=r.message,
        skip_reason=r.skip_reason,
        created_at=r.created_at,
        sent_at=r.sent_at,
    )


@router.get("/reminders", response_model=list[ReminderOut])
async def list_reminders(
    ctx: CurrentBusiness,
    session: SessionDep,
    status_: Annotated[ReminderStatus | None, Query(alias="status")] = None,
) -> list[ReminderOut]:
    today = docs.today_sa()
    # Cheap and idempotent: make sure today's reminders exist even if the worker is down.
    await reminder_svc.plan_reminders(session, ctx.business, today)
    rows = await reminder_svc.list_reminders(session, ctx, status_)
    return [_reminder_out(r, inv, today) for r, inv in rows]


@router.post("/reminders/{reminder_id}/{action}", response_model=ReminderOut)
async def mark_reminder(
    reminder_id: uuid.UUID, action: str, ctx: CurrentBusiness, session: SessionDep
) -> ReminderOut:
    statuses = {
        "sent": ReminderStatus.sent,
        "skip": ReminderStatus.skipped,
        "reopen": ReminderStatus.due,
    }
    if action not in statuses:
        raise HTTPException(404, "Unknown action")
    try:
        r = await reminder_svc.mark(session, ctx, reminder_id, statuses[action])
    except reminder_svc.ReminderError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    async with errors("Invoice"):
        inv = await docs.get_invoice(session, ctx, r.invoice_id)
    return _reminder_out(r, inv, docs.today_sa())


@router.post(
    "/invoices/{invoice_id}/remind", response_model=ReminderOut, status_code=status.HTTP_201_CREATED
)
async def remind_now(
    invoice_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep
) -> ReminderOut:
    today = docs.today_sa()
    async with errors("Invoice"):
        inv = await docs.get_invoice(session, ctx, invoice_id)
    try:
        r = await reminder_svc.remind_now(session, ctx, inv, today)
    except reminder_svc.ReminderError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    return _reminder_out(r, inv, today)


@router.get("/reminder-rules", response_model=list[ReminderRuleOut])
async def get_rules(ctx: CurrentBusiness, session: SessionDep) -> list[ReminderRuleOut]:
    rules = await reminder_svc.get_rules(session, ctx.business_id)
    return [
        ReminderRuleOut(
            id=r.id, days_offset=r.days_offset, tone=r.tone, channel=r.channel, active=r.active
        )
        for r in rules
    ]


@router.put("/reminder-rules", response_model=list[ReminderRuleOut])
async def put_rules(
    data: ReminderRulesIn, ctx: BusinessAdmin, session: SessionDep
) -> list[ReminderRuleOut]:
    rules = await reminder_svc.replace_rules(session, ctx, [r.model_dump() for r in data.rules])
    return [
        ReminderRuleOut(
            id=r.id, days_offset=r.days_offset, tone=r.tone, channel=r.channel, active=r.active
        )
        for r in rules
    ]
