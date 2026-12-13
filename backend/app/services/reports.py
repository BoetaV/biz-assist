"""Business metrics for the dashboard and the monthly report (CLAUDE.md §7).

`compute_metrics` is pure: it takes plain rows (loaded by `load_inputs`) and a period, and
returns a JSON-ready dict. Everything is unit-tested in tests/test_reports.py.

Definitions
- Revenue: invoiced amounts excl. VAT, less credit notes (excl. VAT), by issue date.
- Invoiced: the same incl. VAT. Collected: payments received less refunds (incl. VAT), by date.
- Collection rate: collected / invoiced for the period (can exceed 100% when old debt is paid).
- Outstanding / overdue / ageing: reconstructed as at the period end from payments and
  credits up to that date, so past reports show what was owed then.
- DSO: outstanding at period end / invoiced over the 90 days to that date x 90.
- Quote conversion: of the quotes sent in the period, the share accepted or invoiced.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    CreditNote,
    Customer,
    DocumentLine,
    Invoice,
    InvoiceStatus,
    Payment,
    Quote,
    QuoteStatus,
    Refund,
    RefundStatus,
)
from app.services.debtors import age_balances
from app.services.totals import ZERO

Period = str  # "YYYY-MM"


# --- rows -----------------------------------------------------------------------------


@dataclass(frozen=True)
class InvoiceRow:
    id: uuid.UUID
    customer_id: uuid.UUID
    issue_date: date
    due_date: date
    subtotal: Decimal
    total: Decimal


@dataclass(frozen=True)
class PaymentRow:
    invoice_id: uuid.UUID
    paid_at: date
    amount: Decimal


@dataclass(frozen=True)
class CreditRow:
    invoice_id: uuid.UUID
    customer_id: uuid.UUID
    issue_date: date
    subtotal: Decimal
    total: Decimal


@dataclass(frozen=True)
class LineRow:
    invoice_id: uuid.UUID
    product_id: uuid.UUID | None
    description: str
    line_total: Decimal


@dataclass(frozen=True)
class QuoteRow:
    sent_on: date
    accepted_on: date | None
    won: bool  # accepted or converted to an invoice


@dataclass
class Inputs:
    invoices: list[InvoiceRow] = field(default_factory=list)
    payments: list[PaymentRow] = field(default_factory=list)
    credits: list[CreditRow] = field(default_factory=list)
    lines: list[LineRow] = field(default_factory=list)
    quotes: list[QuoteRow] = field(default_factory=list)
    customer_created: dict[uuid.UUID, date] = field(default_factory=dict)
    customer_names: dict[uuid.UUID, str] = field(default_factory=dict)


# --- helpers --------------------------------------------------------------------------


def month_bounds(period: Period) -> tuple[date, date]:
    year, month = (int(x) for x in period.split("-"))
    start = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    return start, nxt - timedelta(days=1)


def shift_period(period: Period, months: int) -> Period:
    year, month = (int(x) for x in period.split("-"))
    idx = year * 12 + (month - 1) + months
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def period_of(d: date) -> Period:
    return f"{d.year:04d}-{d.month:02d}"


def _in(d: date, start: date, end: date) -> bool:
    return start <= d <= end


def _money(d: Decimal) -> str:
    return f"{d.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):.2f}"


def _ratio(num: Decimal, den: Decimal) -> float | None:
    if den <= 0:
        return None
    return float((num / den).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))


def _change(current: Decimal, previous: Decimal) -> float | None:
    """Fractional change; None when there's nothing to compare with."""
    if previous <= 0:
        return None
    return float(
        ((current - previous) / previous).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    )


def _sum(values: Iterable[Decimal]) -> Decimal:
    return sum(values, ZERO)


# --- the maths ------------------------------------------------------------------------


def revenue(inp: Inputs, start: date, end: date) -> Decimal:
    return _sum(i.subtotal for i in inp.invoices if _in(i.issue_date, start, end)) - _sum(
        c.subtotal for c in inp.credits if _in(c.issue_date, start, end)
    )


def invoiced(inp: Inputs, start: date, end: date) -> Decimal:
    return _sum(i.total for i in inp.invoices if _in(i.issue_date, start, end)) - _sum(
        c.total for c in inp.credits if _in(c.issue_date, start, end)
    )


def collected(inp: Inputs, start: date, end: date) -> Decimal:
    return _sum(p.amount for p in inp.payments if _in(p.paid_at, start, end))


def balances_at(inp: Inputs, as_of: date) -> list[tuple[date, Decimal]]:
    """(due date, amount still owed) per invoice, as it stood at the end of `as_of`."""
    paid: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    for p in inp.payments:
        if p.paid_at <= as_of:
            paid[p.invoice_id] += p.amount
    for c in inp.credits:
        if c.issue_date <= as_of:
            paid[c.invoice_id] += c.total
    out = []
    for i in inp.invoices:
        if i.issue_date <= as_of:
            owed = i.total - paid[i.id]
            if owed > 0:
                out.append((i.due_date, owed))
    return out


def compute_metrics(inp: Inputs, period: Period, as_of: date | None = None) -> dict[str, Any]:
    """All KPIs for `period`. `as_of` cuts a month short (month-to-date dashboards)."""
    start, month_end = month_bounds(period)
    end = min(month_end, as_of) if as_of else month_end

    rev = revenue(inp, start, end)
    inv_incl = invoiced(inp, start, end)
    coll = collected(inp, start, end)

    ageing = age_balances(balances_at(inp, end), end)
    last_90 = invoiced(inp, end - timedelta(days=89), end)
    dso = (
        int((ageing.total / last_90 * 90).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if last_90 > 0
        else None
    )

    period_invoices = [i for i in inp.invoices if _in(i.issue_date, start, end)]
    sent_quotes = [q for q in inp.quotes if _in(q.sent_on, start, end)]
    accepted = [q for q in inp.quotes if q.accepted_on and _in(q.accepted_on, start, end)]
    days_to_accept = [(q.accepted_on - q.sent_on).days for q in accepted if q.accepted_on]

    # Same-length window last month / last year, so month-to-date compares fairly.
    def window(months: int) -> tuple[date, date]:
        p_start, p_end = month_bounds(shift_period(period, months))
        return p_start, min(p_end, p_start + (end - start))

    prev = window(-1)
    last_year = window(-12)

    by_customer: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    for i in period_invoices:
        by_customer[i.customer_id] += i.subtotal
    for c in inp.credits:
        if _in(c.issue_date, start, end):
            by_customer[c.customer_id] -= c.subtotal
    top_customers = sorted(
        ((cid, amt) for cid, amt in by_customer.items() if amt > 0),
        key=lambda x: (-x[1], inp.customer_names.get(x[0], "")),
    )[:5]

    period_ids = {i.id for i in period_invoices}
    by_product: dict[str, tuple[str, Decimal]] = {}
    for ln in inp.lines:
        if ln.invoice_id not in period_ids:
            continue
        name = ln.description.split("\n", 1)[0].strip()[:80]
        key = str(ln.product_id) if ln.product_id else name.lower()
        label, amt = by_product.get(key, (name, ZERO))
        by_product[key] = (label, amt + ln.line_total)
    top_products = sorted(by_product.values(), key=lambda x: (-x[1], x[0]))[:5]

    trend = []
    for k in range(-11, 1):
        p = shift_period(period, k)
        t_start, t_end = month_bounds(p)
        t_end = min(t_end, end)
        trend.append(
            {
                "period": p,
                "revenue": _money(revenue(inp, t_start, t_end)),
                "invoiced": _money(invoiced(inp, t_start, t_end)),
                "collected": _money(collected(inp, t_start, t_end)),
            }
        )

    return {
        "period": period,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "partial": end < month_end,
        "revenue": _money(rev),
        "invoiced": _money(inv_incl),
        "collected": _money(coll),
        "collection_rate": _ratio(coll, inv_incl),
        "outstanding": _money(ageing.total),
        "overdue": _money(ageing.overdue),
        "dso_days": dso,
        "invoice_count": len(period_invoices),
        "average_invoice": _money(inv_incl / len(period_invoices)) if period_invoices else None,
        "quotes_sent": len(sent_quotes),
        "quote_conversion": _ratio(
            Decimal(sum(q.won for q in sent_quotes)), Decimal(len(sent_quotes))
        ),
        "avg_days_to_accept": (
            round(sum(days_to_accept) / len(days_to_accept), 1) if days_to_accept else None
        ),
        "active_customers": len({i.customer_id for i in period_invoices}),
        "new_customers": sum(1 for d in inp.customer_created.values() if _in(d, start, end)),
        "top_customers": [
            {
                "name": inp.customer_names.get(cid, "Unknown"),
                "revenue": _money(amt),
                "share": _ratio(amt, rev),
            }
            for cid, amt in top_customers
        ],
        "top_products": [
            {"name": name, "revenue": _money(amt), "share": _ratio(amt, rev)}
            for name, amt in top_products
        ],
        "ageing": {
            "current": _money(ageing.current),
            "d30": _money(ageing.d30),
            "d60": _money(ageing.d60),
            "d90": _money(ageing.d90),
            "d120": _money(ageing.d120),
        },
        "trend": trend,
        "change": {
            "revenue_mom": _change(rev, revenue(inp, *prev)),
            "revenue_yoy": _change(rev, revenue(inp, *last_year)),
            "collected_mom": _change(coll, collected(inp, *prev)),
            "collected_yoy": _change(coll, collected(inp, *last_year)),
        },
    }


# --- loading --------------------------------------------------------------------------


async def load_inputs(session: AsyncSession, business_id: uuid.UUID, until: date) -> Inputs:
    """Every row the metrics need, up to `until` (13 months is plenty for trends + YoY, but
    outstanding balances need older invoices too, so invoices aren't date-limited)."""
    issued = (
        InvoiceStatus.sent,
        InvoiceStatus.partially_paid,
        InvoiceStatus.paid,
        InvoiceStatus.credited,
    )
    invoices = (
        await session.execute(
            select(
                Invoice.id,
                Invoice.customer_id,
                Invoice.issue_date,
                Invoice.due_date,
                Invoice.subtotal,
                Invoice.total,
            ).where(
                Invoice.business_id == business_id,
                Invoice.status.in_(issued),
                Invoice.issue_date <= until,
            )
        )
    ).all()
    payments = (
        await session.execute(
            select(Payment.invoice_id, Payment.paid_at, Payment.amount).where(
                Payment.business_id == business_id, Payment.paid_at <= until
            )
        )
    ).all()
    # Money given back counts against the month it went out, like a negative payment.
    returned = (
        await session.execute(
            select(Refund.invoice_id, Refund.effective_on, -Refund.amount).where(
                Refund.business_id == business_id,
                Refund.status == RefundStatus.succeeded,
                Refund.effective_on <= until,
            )
        )
    ).all()
    credits = (
        await session.execute(
            select(
                CreditNote.invoice_id,
                CreditNote.customer_id,
                CreditNote.issue_date,
                CreditNote.subtotal,
                CreditNote.total,
            ).where(CreditNote.business_id == business_id, CreditNote.issue_date <= until)
        )
    ).all()
    window_start = date(until.year - 1, until.month, 1) - timedelta(days=1)
    lines = (
        await session.execute(
            select(
                DocumentLine.invoice_id,
                DocumentLine.product_id,
                DocumentLine.description,
                DocumentLine.line_total,
            )
            .join(Invoice, Invoice.id == DocumentLine.invoice_id)
            .where(
                Invoice.business_id == business_id,
                Invoice.status.in_(issued),
                Invoice.issue_date > window_start,
                Invoice.issue_date <= until,
            )
        )
    ).all()
    quotes = (
        await session.execute(
            select(Quote.sent_at, Quote.accepted_at, Quote.status).where(
                Quote.business_id == business_id, Quote.sent_at.is_not(None)
            )
        )
    ).all()
    customers = (
        await session.execute(
            select(Customer.id, Customer.name, Customer.created_at).where(
                Customer.business_id == business_id
            )
        )
    ).all()

    from app.services.documents import SA_TZ

    def local(dt: Any) -> date:
        # Timestamps are UTC (SQLite returns them naive); dates are Johannesburg dates.
        from datetime import UTC

        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(SA_TZ).date()  # type: ignore[no-any-return]

    return Inputs(
        invoices=[InvoiceRow(*r) for r in invoices],
        payments=[PaymentRow(*r) for r in payments]
        + [PaymentRow(inv_id, on, amt) for inv_id, on, amt in returned if on],
        credits=[CreditRow(*r) for r in credits],
        lines=[LineRow(inv_id, pid, desc, amt) for inv_id, pid, desc, amt in lines if inv_id],
        quotes=[
            QuoteRow(
                sent_on=local(sent),
                accepted_on=local(acc) if acc else None,
                won=status in (QuoteStatus.accepted, QuoteStatus.converted),
            )
            for sent, acc, status in quotes
            if local(sent) <= until
        ],
        customer_created={cid: local(created) for cid, _, created in customers},
        customer_names={cid: name for cid, name, _ in customers},
    )
