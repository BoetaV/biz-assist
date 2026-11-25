"""Monthly business reports: metrics + AI narrative, stored per business and period.

Generated on the 1st of each month for the previous month (worker), or on demand. If Claude
isn't configured or the call fails, a rule-based narrative from the same metrics is used, so
a report always exists; `narrative_source` records which.
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations import claude
from app.models import Business, Invoice, MonthlyReport
from app.services import reports
from app.services.formatting import format_date

_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def period_label(period: str) -> str:
    year, month = (int(x) for x in period.split("-"))
    return f"{_MONTHS[month - 1]} {year}"


def _r(value: str | Decimal | None) -> str:
    """R 12 345 for prose (whole rands)."""
    n = int(Decimal(value or 0).quantize(Decimal("1")))
    return f"R {n:,}".replace(",", " ")


def _pct(ratio: float | None) -> str:
    return f"{round((ratio or 0) * 100)}%"


def rules_narrative(m: dict[str, Any], label: str) -> claude.Narrative:
    """Deterministic summary when Claude isn't available. Plain and factual."""
    so_far = m.get("partial")
    when = f"So far in {label}" if so_far else f"In {label}"
    revenue, collected = Decimal(m["revenue"]), Decimal(m["collected"])
    outstanding, overdue = Decimal(m["outstanding"]), Decimal(m["overdue"])

    if m["invoice_count"] == 0 and collected == 0:
        summary = (
            f"{when} no invoices were sent and no payments were recorded. "
            f"{'You are still owed ' + _r(outstanding) + '. ' if outstanding else ''}"
            "Once you send invoices, this report shows your revenue, what you collected, "
            "who owes you and how quickly customers pay."
        )
        recs = [
            (
                "Send your next invoice from the app",
                "Every invoice sent here feeds this "
                "report automatically, with VAT and numbering handled for you.",
            ),
            (
                "Load your customers and products",
                "Importing them from a spreadsheet makes quoting and invoicing take seconds.",
            ),
            (
                "Turn on payment reminders",
                "Reminders go out before and after due dates so "
                "you don't have to remember to chase.",
            ),
        ]
    else:
        parts = [
            f"{when} you invoiced {_r(m['invoiced'])} ({_r(revenue)} excluding VAT) "
            f"across {m['invoice_count']} invoice{'s' if m['invoice_count'] != 1 else ''}."
        ]
        mom = m["change"]["revenue_mom"]
        if mom is not None and not so_far:
            direction = "up" if mom >= 0 else "down"
            parts.append(f"Revenue is {direction} {_pct(abs(mom))} on last month.")
        parts.append(
            f"You collected {_r(collected)}"
            + (
                f", {_pct(m['collection_rate'])} of what you invoiced."
                if m["collection_rate"] is not None
                else "."
            )
        )
        if outstanding:
            parts.append(
                f"Customers owe you {_r(outstanding)}"
                + (f", of which {_r(overdue)} is overdue." if overdue else ", none of it overdue.")
            )
        if m["dso_days"] is not None:
            parts.append(f"On average customers take about {m['dso_days']} days to pay (DSO).")
        if m["top_customers"]:
            top = m["top_customers"][0]
            if (top["share"] or 0) >= 0.4:
                parts.append(f"{top['name']} brought in {_pct(top['share'])} of revenue.")
        if m["quotes_sent"]:
            parts.append(
                f"You sent {m['quotes_sent']} quote{'s' if m['quotes_sent'] != 1 else ''}"
                f" and won {_pct(m['quote_conversion'])} of them."
            )
        summary = " ".join(parts)

        candidates: list[tuple[str, str]] = []
        if overdue:
            candidates.append(
                (
                    "Chase overdue invoices this week",
                    f"{_r(overdue)} is overdue. Send the reminders waiting on the "
                    "Debtors page and phone the biggest amounts first.",
                )
            )
        if m["quotes_sent"] and (m["quote_conversion"] or 0) < 0.5:
            candidates.append(
                (
                    "Follow up on open quotes",
                    f"Only {_pct(m['quote_conversion'])} of quotes were won. A quick "
                    "WhatsApp a few days after sending often closes the gap.",
                )
            )
        if m["top_customers"] and (m["top_customers"][0]["share"] or 0) >= 0.5:
            name = m["top_customers"][0]["name"]
            candidates.append(
                (
                    f"Spread risk beyond {name}"[:120],
                    f"{name} is {_pct(m['top_customers'][0]['share'])} of revenue. "
                    "Winning two or three more regular customers reduces that risk.",
                )
            )
        if m["dso_days"] and m["dso_days"] > 45:
            candidates.append(
                (
                    "Ask for deposits on bigger jobs",
                    f"Customers take about {m['dso_days']} days to pay. A deposit "
                    "upfront keeps cash coming in while work is under way.",
                )
            )
        if m["collection_rate"] is not None and m["collection_rate"] < 0.8:
            candidates.append(
                (
                    "Send statements to customers who owe",
                    f"You collected {_pct(m['collection_rate'])} of what you "
                    "invoiced. A statement shows each customer exactly what's due.",
                )
            )
        candidates += [
            (
                "Invoice as soon as the job is done",
                "The sooner the invoice goes out, the sooner the payment clock starts.",
            ),
            (
                "Review your prices for next month",
                "Check that your most-sold items still cover your costs after any supplier "
                "increases.",
            ),
            (
                "Keep customer WhatsApp consent up to date",
                "Customers who've agreed to WhatsApp can get automatic reminders, so you "
                "spend less time chasing.",
            ),
        ]
        recs = candidates[:3]

    return claude.Narrative(
        summary=summary,
        recommendations=[claude.Recommendation(title=t, detail=d) for t, d in recs],
    )


async def metrics_for(
    session: AsyncSession, business_id: uuid.UUID, period: str, as_of: date | None = None
) -> dict[str, Any]:
    _, month_end = reports.month_bounds(period)
    until = min(month_end, as_of) if as_of else month_end
    inputs = await reports.load_inputs(session, business_id, until)
    return reports.compute_metrics(inputs, period, as_of=until)


async def generate(
    session: AsyncSession, business: Business, period: str, today: date
) -> MonthlyReport:
    """Create or refresh the report for `period` (month-to-date if it's the current month)."""
    as_of = today if reports.period_of(today) == period else None
    metrics = await metrics_for(session, business.id, period, as_of)
    label = period_label(period)
    source, model = "rules", None
    try:
        narrative, model = await claude.monthly_narrative(
            session,
            business_id=business.id,
            business_name=business.trading_name or business.name,
            metrics=metrics,
            period_label=label,
            end_label=format_date(date.fromisoformat(metrics["end"])),
        )
        source = "claude"
    except claude.ClaudeUnavailableError:
        narrative = rules_narrative(metrics, label)

    report = (
        await session.execute(
            select(MonthlyReport).where(
                MonthlyReport.business_id == business.id, MonthlyReport.period == period
            )
        )
    ).scalar_one_or_none()
    if report is None:
        report = MonthlyReport(business_id=business.id, period=period)
        session.add(report)
    report.metrics = metrics
    report.narrative = narrative.summary
    report.recommendations = [r.model_dump() for r in narrative.recommendations]
    report.narrative_source = source
    report.model = model
    report.generated_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(report)
    return report


async def generate_for_all(session: AsyncSession, today: date) -> int:
    """Worker: last month's report for every business that has ever issued an invoice."""
    period = reports.shift_period(reports.period_of(today), -1)
    count = 0
    businesses = (await session.execute(select(Business))).scalars().all()
    for business in businesses:
        has_invoices = (
            await session.execute(
                select(Invoice.id)
                .where(Invoice.business_id == business.id, Invoice.number.is_not(None))
                .limit(1)
            )
        ).first()
        if has_invoices:
            await generate(session, business, period, today)
            count += 1
    return count


# --- rendering ------------------------------------------------------------------------


def trend_svg(trend: list[dict[str, str]], accent: str) -> str:
    """12-month revenue (excl. VAT, light) vs collected (accent) bar chart as inline SVG, for
    the PDF (WeasyPrint has no JavaScript). Labelled axis, gridlines, one colour per series."""
    w, h, left, bottom, top = 640, 200, 56, 24, 10
    values = [Decimal(t["invoiced"]) for t in trend] + [Decimal(t["collected"]) for t in trend]
    peak = max([*values, Decimal(1)])
    step = _nice_step(peak)
    ymax = step * ((peak / step).to_integral_value(rounding="ROUND_CEILING"))
    plot_w, plot_h = w - left - 8, h - bottom - top
    group = plot_w / len(trend)
    bar = group * 0.32
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
        'role="img" aria-label="Invoiced and collected, last 12 months">'
    ]
    # Gridlines on round steps (R0, R2k, R4k, R6k), never fractions of a step.
    for k in range(int(ymax / step) + 1):
        v = step * k
        y = top + plot_h - float(v / ymax) * plot_h
        out.append(f'<line x1="{left}" x2="{w - 8}" y1="{y:.1f}" y2="{y:.1f}" stroke="#E6EAF2"/>')
        out.append(
            f'<text x="{left - 6}" y="{y + 3:.1f}" font-size="9" fill="#64748B" '
            f'text-anchor="end">{_short_rand(v)}</text>'
        )
    for i, t in enumerate(trend):
        x0 = left + i * group + group * 0.16
        for j, (key, colour) in enumerate((("invoiced", "#A9BFFB"), ("collected", accent))):
            v = Decimal(t[key])
            bh = float(v / ymax) * plot_h if ymax else 0
            out.append(
                f'<rect x="{x0 + j * (bar + 2):.1f}" y="{top + plot_h - bh:.1f}" '
                f'width="{bar:.1f}" height="{bh:.1f}" rx="2" fill="{colour}"/>'
            )
        month = _MONTHS[int(t["period"][5:]) - 1][:3]
        out.append(
            f'<text x="{left + i * group + group / 2:.1f}" y="{h - 8}" font-size="9" '
            f'fill="#64748B" text-anchor="middle">{month}</text>'
        )
    out.append("</svg>")
    return "".join(out)


def _nice_step(peak: Decimal) -> Decimal:
    raw = peak / 4
    magnitude = Decimal(10) ** (len(str(int(raw))) - 1) if raw >= 1 else Decimal(1)
    for m in (1, 2, 5, 10):
        if raw <= magnitude * m:
            return magnitude * m
    return magnitude * 10


def _short_rand(v: Decimal) -> str:
    if v >= 1_000_000:
        return f"R{v / 1_000_000:.1f}m".replace(".0m", "m")
    if v >= 1000:
        return f"R{v / 1000:.1f}k".replace(".0k", "k")
    return f"R{v:.0f}"
