import re
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Response
from fastapi.responses import HTMLResponse
from sqlalchemy import select

from app.api.v1._documents import html_response, pdf_response
from app.core.config import get_settings
from app.core.deps import BusinessAdmin, BusinessContext, CurrentBusiness, SessionDep
from app.models import Invoice, MonthlyReport
from app.schemas.reports import DashboardOut, MonthlyReportItem, MonthlyReportOut, Recommendation
from app.services import monthly_reports as svc
from app.services import reports
from app.services.documents import today_sa
from app.services.rendering import render_report_html, render_report_pdf

router = APIRouter(prefix="/reports", tags=["reports"])
PeriodParam = Annotated[str, Path(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


def _out(r: MonthlyReport) -> MonthlyReportOut:
    return MonthlyReportOut(
        id=r.id,
        period=r.period,
        label=svc.period_label(r.period),
        metrics=r.metrics,
        narrative=r.narrative,
        recommendations=[Recommendation.model_validate(x) for x in r.recommendations],
        narrative_source=r.narrative_source,
        model=r.model,
        generated_at=r.generated_at,
    )


@router.get("/dashboard", response_model=DashboardOut)
async def dashboard(ctx: CurrentBusiness, session: SessionDep) -> DashboardOut:
    """This month so far, compared with the same days of last month and last year."""
    today = today_sa()
    metrics = await svc.metrics_for(session, ctx.business_id, reports.period_of(today), today)
    any_invoice = (
        await session.execute(
            select(Invoice.id)
            .where(Invoice.business_id == ctx.business_id, Invoice.number.is_not(None))
            .limit(1)
        )
    ).first()
    return DashboardOut(
        metrics=metrics,
        has_activity=any_invoice is not None,
        ai_enabled=get_settings().claude_enabled,
    )


@router.get("/monthly", response_model=list[MonthlyReportItem])
async def list_reports(ctx: CurrentBusiness, session: SessionDep) -> list[MonthlyReportItem]:
    rows = (
        await session.execute(
            select(MonthlyReport)
            .where(MonthlyReport.business_id == ctx.business_id)
            .order_by(MonthlyReport.period.desc())
        )
    ).scalars()
    return [
        MonthlyReportItem(
            period=r.period,
            label=svc.period_label(r.period),
            revenue=r.metrics["revenue"],
            collected=r.metrics["collected"],
            overdue=r.metrics["overdue"],
            partial=r.metrics.get("partial", False),
            narrative_source=r.narrative_source,
            generated_at=r.generated_at,
        )
        for r in rows
    ]


async def _get(ctx: BusinessContext, session: SessionDep, period: str) -> MonthlyReport:
    report = (
        await session.execute(
            select(MonthlyReport).where(
                MonthlyReport.business_id == ctx.business_id, MonthlyReport.period == period
            )
        )
    ).scalar_one_or_none()
    if report is None:
        raise HTTPException(404, "No report for this month yet")
    return report


@router.post("/monthly/{period}/generate", response_model=MonthlyReportOut)
async def generate(
    period: PeriodParam, ctx: BusinessAdmin, session: SessionDep
) -> MonthlyReportOut:
    today = today_sa()
    if period > reports.period_of(today):
        raise HTTPException(422, "That month hasn't started yet")
    return _out(await svc.generate(session, ctx.business, period, today))


@router.get("/monthly/{period}", response_model=MonthlyReportOut)
async def get_report(
    period: PeriodParam, ctx: CurrentBusiness, session: SessionDep
) -> MonthlyReportOut:
    return _out(await _get(ctx, session, period))


@router.get("/monthly/{period}/html", response_class=HTMLResponse)
async def report_html(
    period: PeriodParam, ctx: CurrentBusiness, session: SessionDep
) -> HTMLResponse:
    return html_response(render_report_html(ctx.business, await _get(ctx, session, period)))


@router.get("/monthly/{period}/pdf")
async def report_pdf(
    period: PeriodParam, ctx: CurrentBusiness, session: SessionDep, download: bool = True
) -> Response:
    report = await _get(ctx, session, period)
    pdf = await render_report_pdf(ctx.business, report)
    name = re.sub(r"[^\w-]+", "-", ctx.business.trading_name or ctx.business.name)[:40]
    return pdf_response(pdf, f"Report-{period}-{name}.pdf", download=download)
