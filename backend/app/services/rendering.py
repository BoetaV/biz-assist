"""Render quotes and invoices to HTML (live preview) and PDF (WeasyPrint), from one template."""

import asyncio
from datetime import UTC
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.core.config import get_settings
from app.models import Business, CreditNote, Invoice, Quote
from app.services.formatting import format_date, format_pct, format_qty, format_zar
from app.services.totals import ZERO, LineInput, calculate

Kind = Literal["quote", "invoice", "credit_note"]
Doc = Quote | Invoice | CreditNote

TEMPLATES = Path(__file__).resolve().parent.parent / "templates" / "pdf"

_env = Environment(
    loader=FileSystemLoader(TEMPLATES),
    autoescape=select_autoescape(["html"]),
    trim_blocks=True,
    lstrip_blocks=True,
)
_env.filters.update(zar=format_zar, date=format_date, qty=format_qty, pct=format_pct)


def _soft(hex_color: str) -> str:
    """A very light tint of the brand colour for the 'Balance due' row."""
    r, g, b = (int(hex_color[i : i + 2], 16) for i in (1, 3, 5))

    def mix(c: int) -> int:
        return round(c + (255 - c) * 0.9)

    return f"#{mix(r):02x}{mix(g):02x}{mix(b):02x}"


def _title(kind: Kind, business: Business) -> str:
    if kind == "quote":
        return "Quotation"
    if kind == "credit_note":
        return "Credit Note"
    # SARS requires the words "Tax Invoice" on a VAT vendor's invoice, and only then.
    return "Tax Invoice" if business.vat_registered else "Invoice"


def _badge(kind: Kind, doc: Doc) -> tuple[str | None, str]:
    if isinstance(doc, CreditNote):
        return None, ""
    status = doc.status.value
    if status == "draft":
        return "DRAFT", ""
    if kind == "invoice" and status == "void":
        return "VOID", "void"
    if kind == "invoice" and status == "paid":
        return "PAID", "paid"
    return None, ""


def render_html(
    kind: Kind,
    business: Business,
    doc: Doc,
    *,
    source_quote_number: str | None = None,
    for_pdf: bool = False,
    pay_url: str | None = None,
) -> str:
    lines = list(doc.lines)
    totals = calculate(
        [
            LineInput(
                qty=ln.qty,
                unit_price=ln.unit_price,
                discount_pct=ln.discount_pct,
                vat_rate=ln.vat_rate,
            )
            for ln in lines
        ]
    )
    rates = {ln.vat_rate for ln in lines}
    badge, badge_class = _badge(kind, doc)
    accent = business.brand_color or "#3B6EF6"
    context: dict[str, Any] = {
        "kind": kind,
        "title": _title(kind, business),
        "number": doc.number,
        "badge": badge,
        "badge_class": badge_class,
        "business": business,
        "customer": doc.customer,
        "doc": doc,
        "lines": lines,
        "has_discount": any(ln.discount_pct > ZERO for ln in lines),
        # Only worth a column when the rate differs between lines.
        "show_vat_column": business.vat_registered and len(rates) > 1,
        "vat_breakdown": [b for b in totals.vat_breakdown if b.rate > 0],
        "accent": accent,
        "accent_soft": _soft(accent),
        "logo_url": business.logo_url,
        "source_quote_number": source_quote_number,
        "pay_url": pay_url if kind == "invoice" else None,
        "invoice_number": doc.invoice.number if isinstance(doc, CreditNote) else None,
    }
    return _env.get_template("document.html").render(context)


def _media_file(url: str) -> Path | None:
    """Map a `/media/...` URL (as stored for local logos) to a file inside media_dir."""
    parsed = urlparse(url)
    if parsed.scheme not in ("", "file") or parsed.netloc:
        return None
    if not parsed.path.startswith("/media/"):
        return None
    root = get_settings().media_dir.resolve()
    path = (root / parsed.path.removeprefix("/media/")).resolve()
    # resolve() + parents check stops "../" escapes out of the media folder.
    return path if root in path.parents and path.is_file() else None


def _make_fetcher() -> Any:
    """WeasyPrint URL fetcher that only loads our own logos (local media or the R2 bucket).

    Anything else (other file:// paths, internal hosts, cloud metadata URLs) is refused, so a
    crafted logo URL can't read server files or probe the internal network (SSRF).
    """
    from weasyprint.urls import URLFetcher, URLFetcherResponse

    settings = get_settings()
    r2_prefix = settings.r2_public_url.rstrip("/") + "/" if settings.r2_public_url else None

    class SafeFetcher(URLFetcher):  # type: ignore[misc]
        def fetch(self, url: str, headers: Any = None) -> Any:
            if (path := _media_file(url)) is not None:
                return URLFetcherResponse(url, body=path.read_bytes())
            if r2_prefix and url.startswith(r2_prefix):
                return super().fetch(url, headers)
            raise ValueError(f"Blocked resource: {url}")

    return SafeFetcher(timeout=10, allowed_protocols=("file", "https"))


def _write_pdf(html: str) -> bytes:
    from weasyprint import HTML

    # base_url lets "/media/..." resolve; the fetcher decides what may actually load.
    pdf: bytes = HTML(string=html, base_url="file:///", url_fetcher=_make_fetcher()).write_pdf()
    return pdf


async def render_pdf(
    kind: Kind,
    business: Business,
    doc: Doc,
    *,
    source_quote_number: str | None = None,
    pay_url: str | None = None,
) -> bytes:
    html = render_html(
        kind,
        business,
        doc,
        source_quote_number=source_quote_number,
        for_pdf=True,
        pay_url=pay_url,
    )
    # WeasyPrint is CPU-bound and synchronous: keep it off the event loop.
    return await asyncio.to_thread(_write_pdf, html)


def pdf_filename(kind: Kind, business: Business, doc: Doc) -> str:
    name = (business.trading_name or business.name).replace(" ", "-")
    safe = "".join(ch for ch in name if ch.isalnum() or ch in "-_")[:40] or "document"
    return f"{doc.number or f'{kind}-draft'}-{safe}.pdf"


def render_statement_html(business: Business, customer: Any, statement: Any) -> str:
    accent = business.brand_color or "#3B6EF6"
    return _env.get_template("statement.html").render(
        business=business, customer=customer, st=statement, accent=accent
    )


async def render_statement_pdf(business: Business, customer: Any, statement: Any) -> bytes:
    html = render_statement_html(business, customer, statement)
    return await asyncio.to_thread(_write_pdf, html)


async def render_delivery_pdf(business: Business, note: Any) -> bytes:
    from zoneinfo import ZoneInfo

    from markupsafe import Markup

    from app.services.delivery_qr import qr_svg

    settings = get_settings()
    at = note.delivered_at
    if at is not None:
        at = (at if at.tzinfo else at.replace(tzinfo=UTC)).astimezone(ZoneInfo(settings.timezone))
    html = _env.get_template("delivery_note.html").render(
        business=business,
        note=note,
        accent=business.brand_color or "#3B6EF6",
        qr=Markup(qr_svg(note.id)),  # noqa: S704 - our own SVG, no user input in it
        delivered_on=at.date() if at else None,
        wa_number=settings.whatsapp_display_number if settings.whatsapp_enabled else None,
    )
    return await asyncio.to_thread(_write_pdf, html)


async def render_evidence_pdf(
    business: Business, invoice: Invoice, events: Any, messages: Any
) -> bytes:
    from zoneinfo import ZoneInfo

    from app.models import WaDirection
    from app.services.documents import today_sa

    tz = ZoneInfo(get_settings().timezone)

    def row(m: Any) -> dict[str, str]:
        at = m.sent_at or m.created_at
        at = (at if at.tzinfo else at.replace(tzinfo=UTC)).astimezone(tz)
        inbound = m.direction is WaDirection.inbound
        return {
            "day": f"{format_date(at.date())}, {at:%H:%M}",
            "who": "Customer" if inbound else f"You ({m.status.value})",
            "body": m.body,
        }

    html = _env.get_template("evidence.html").render(
        business=business,
        invoice=invoice,
        events=events,
        messages=[row(m) for m in messages],
        today=today_sa(),
        accent=business.brand_color or "#3B6EF6",
    )
    return await asyncio.to_thread(_write_pdf, html)


_DASH = chr(0x2013)  # en dash for "no value"


def _pct0(ratio: float | None) -> str:
    return _DASH if ratio is None else f"{round(ratio * 100)}%"


_env.filters["pct0"] = _pct0


def _delta(change: float | None, *, good_when_up: bool = True) -> tuple[str | None, str]:
    if change is None:
        return None, "flat"
    arrow = "▲" if change >= 0 else "▼"
    good = (change >= 0) == good_when_up
    return f"{arrow} {abs(round(change * 100))}% vs last month", "up" if good else "down"


def render_report_html(business: Business, report: Any) -> str:
    from datetime import date as _date

    from app.services.monthly_reports import period_label, trend_svg

    m = report.metrics
    accent = business.brand_color or "#3B6EF6"
    rev_delta, rev_cls = _delta(m["change"]["revenue_mom"])
    col_delta, col_cls = _delta(m["change"]["collected_mom"])
    overdue = float(m["overdue"])
    kpis = [
        {
            "label": "Revenue (excl. VAT)",
            "value": format_zar(m["revenue"]),
            "delta": rev_delta,
            "delta_class": rev_cls,
        },
        {
            "label": "Cash collected",
            "value": format_zar(m["collected"]),
            "delta": col_delta,
            "delta_class": col_cls,
        },
        {
            "label": "Owed to you",
            "value": format_zar(m["outstanding"]),
            "delta": None,
            "note": f"{format_zar(m['overdue'])} overdue" if overdue else "none overdue",
        },
        {"label": "Overdue", "value": format_zar(m["overdue"]), "delta": None, "bad": overdue > 0},
        {
            "label": "Collection rate",
            "value": _pct0(m["collection_rate"]),
            "delta": None,
            "note": "collected ÷ invoiced",
        },
        {
            "label": "Days to get paid (DSO)",
            "value": f"{m['dso_days']} days" if m["dso_days"] is not None else _DASH,
            "delta": None,
        },
        {
            "label": "Quotes won",
            "value": _pct0(m["quote_conversion"]),
            "delta": None,
            "note": f"of {m['quotes_sent']} sent"
            + (f" · {m['avg_days_to_accept']} days to yes" if m["avg_days_to_accept"] else ""),
        },
        {
            "label": "Customers",
            "value": str(m["active_customers"]),
            "delta": None,
            "note": f"{m['new_customers']} new · avg invoice "
            + (format_zar(m["average_invoice"]) if m["average_invoice"] else _DASH),
        },
    ]
    return _env.get_template("report.html").render(
        business=business,
        report=report,
        m=m,
        label=period_label(report.period),
        start_label=format_date(_date.fromisoformat(m["start"])),
        end_label=format_date(_date.fromisoformat(m["end"])),
        kpis=kpis,
        accent=accent,
        chart=trend_svg(m["trend"], accent),
    )


async def render_report_pdf(business: Business, report: Any) -> bytes:
    return await asyncio.to_thread(_write_pdf, render_report_html(business, report))
