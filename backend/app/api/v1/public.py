"""Read-only document views for customers, opened from the link in a WhatsApp message.

No login: the signed token in the URL is the permission, and it covers exactly one document.
Drafts are never shown. Everything is loaded through the document's own business.
"""

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import HTMLResponse
from sqlalchemy import select

from app.api.v1._documents import html_response, pdf_response
from app.core.deps import SessionDep
from app.models import Business, Customer, Invoice, InvoiceStatus, Quote, QuoteStatus
from app.schemas.payments import PayActionOut
from app.schemas.whatsapp import PublicDocumentOut
from app.services import documents as docs
from app.services import payments, rendering, share_links
from app.services.debtors import default_period, statement_for

router = APIRouter(prefix="/public", tags=["public"])
_NOT_FOUND = HTTPException(404, "This link isn't valid any more.")

Loaded = tuple[Business, Invoice | Quote | Customer]


async def _load(session: SessionDep, token: str) -> Loaded:
    try:
        kind, object_id = share_links.parse_token(token)
    except share_links.InvalidShareTokenError:
        raise _NOT_FOUND from None
    obj: Invoice | Quote | Customer | None
    if kind == "invoice":
        obj = (
            await session.execute(
                select(Invoice).where(
                    Invoice.id == object_id, Invoice.status != InvoiceStatus.draft
                )
            )
        ).scalar_one_or_none()
    elif kind == "quote":
        obj = (
            await session.execute(
                select(Quote).where(Quote.id == object_id, Quote.status != QuoteStatus.draft)
            )
        ).scalar_one_or_none()
    else:
        obj = await session.get(Customer, object_id)
    if obj is None:
        raise _NOT_FOUND
    business = await session.get(Business, obj.business_id)
    if business is None:
        raise _NOT_FOUND
    # Reload through the tenant-scoped loaders so lines, payments and customer come along.
    if isinstance(obj, Invoice):
        obj = (
            await session.execute(docs.invoice_query_for(business.id).where(Invoice.id == obj.id))
        ).scalar_one()
    elif isinstance(obj, Quote):
        obj = (
            await session.execute(docs.quote_query_for(business.id).where(Quote.id == obj.id))
        ).scalar_one()
    return business, obj


async def _source_ref(session: SessionDep, inv: Invoice) -> str | None:
    if not inv.source_quote_id:
        return None
    ref: str | None = (
        await session.execute(select(Quote.number).where(Quote.id == inv.source_quote_id))
    ).scalar_one_or_none()
    return ref


@router.get("/documents/{token}", response_model=PublicDocumentOut)
async def document(token: str, session: SessionDep) -> PublicDocumentOut:
    business, obj = await _load(session, token)
    today = docs.today_sa()
    base = {
        "business_name": business.trading_name or business.name,
        "logo_url": business.logo_url,
        "brand_color": business.brand_color,
    }
    if isinstance(obj, Invoice):
        account = await payments.active_account(session, business)
        can_pay = account is not None and payments.is_payable(obj)
        return PublicDocumentOut(
            kind="invoice",
            can_pay=can_pay,
            pay_provider=account.provider.value if can_pay and account else None,
            title="Tax invoice" if business.vat_registered else "Invoice",
            number=obj.number,
            customer_name=obj.customer.name,
            status=docs.invoice_status(obj, today),
            issue_date=obj.issue_date,
            due_date=obj.due_date,
            total=obj.total,
            balance=obj.balance,
            **base,
        )
    if isinstance(obj, Quote):
        return PublicDocumentOut(
            kind="quote",
            title="Quote",
            number=obj.number,
            customer_name=obj.customer.name,
            status=docs.quote_status(obj, today),
            issue_date=obj.issue_date,
            due_date=obj.valid_until,
            total=obj.total,
            balance=None,
            **base,
        )
    start, end = default_period(today)
    st = await statement_for(session, business.id, obj, start, end)
    return PublicDocumentOut(
        kind="statement",
        title="Statement",
        number=None,
        customer_name=obj.name,
        status="statement",
        issue_date=end,
        due_date=None,
        total=None,
        balance=st.closing_balance,
        **base,
    )


async def _render(session: SessionDep, token: str, *, pdf: bool) -> tuple[bytes | str, str]:
    business, obj = await _load(session, token)
    if isinstance(obj, Invoice):
        ref = await _source_ref(session, obj)
        pay = await payments.pay_url_for(session, business, obj)
        name = rendering.pdf_filename("invoice", business, obj)
        if pdf:
            return await rendering.render_pdf(
                "invoice", business, obj, source_quote_number=ref, pay_url=pay
            ), name
        return rendering.render_html(
            "invoice", business, obj, source_quote_number=ref, pay_url=pay
        ), name
    if isinstance(obj, Quote):
        name = rendering.pdf_filename("quote", business, obj)
        if pdf:
            return await rendering.render_pdf("quote", business, obj), name
        return rendering.render_html("quote", business, obj), name
    start, end = default_period(docs.today_sa())
    st = await statement_for(session, business.id, obj, start, end)
    name = f"Statement-{end.isoformat()}.pdf"
    if pdf:
        return await rendering.render_statement_pdf(business, obj, st), name
    return rendering.render_statement_html(business, obj, st), name


@router.get("/documents/{token}/html", response_class=HTMLResponse)
async def document_html(token: str, session: SessionDep) -> HTMLResponse:
    html, _ = await _render(session, token, pdf=False)
    assert isinstance(html, str)  # noqa: S101
    response = html_response(html)
    response.headers["X-Robots-Tag"] = "noindex"
    return response


@router.get("/documents/{token}/pdf")
async def document_pdf(token: str, session: SessionDep, download: bool = True) -> Response:
    pdf, name = await _render(session, token, pdf=True)
    assert isinstance(pdf, bytes)  # noqa: S101
    response = pdf_response(pdf, name, download=download)
    response.headers["X-Robots-Tag"] = "noindex"
    return response


@router.post("/documents/{token}/pay", response_model=PayActionOut)
async def pay(token: str, session: SessionDep) -> PayActionOut:
    """Start paying the invoice: where to send the customer's browser (Yoco or PayFast)."""
    try:
        action = await payments.start_payment(session, token)
    except payments.PaymentsError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    return PayActionOut(
        provider=action.provider, method=action.method, url=action.url, fields=action.fields
    )
