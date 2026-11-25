import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status
from fastapi.responses import HTMLResponse

from app.api.v1._documents import errors, html_response, pdf_response
from app.core.deps import BusinessAdmin, CurrentBusiness, SessionDep
from app.models import Invoice, Quote
from app.schemas.common import Page
from app.schemas.document import (
    InvoiceIn,
    InvoiceListItem,
    InvoiceOut,
    InvoiceStatusFilter,
    InvoiceSummary,
    PaymentIn,
    VoidIn,
)
from app.services import documents as svc
from app.services import payments, rendering

router = APIRouter(prefix="/invoices", tags=["invoices"])
I = "Invoice"  # noqa: E741


async def _source_quote_number(session: SessionDep, doc: Invoice) -> str | None:
    if not doc.source_quote_id:
        return None
    quote = await session.get(Quote, doc.source_quote_id)
    return quote.number if quote else None


@router.get("", response_model=Page[InvoiceListItem])
async def list_invoices(
    ctx: CurrentBusiness,
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    status_: Annotated[InvoiceStatusFilter | None, Query(alias="status")] = None,
    customer_id: uuid.UUID | None = None,
    sort: svc.InvoiceSort = "-issue_date",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[InvoiceListItem]:
    return await svc.list_invoices(
        session,
        ctx,
        q=q,
        status=status_,
        customer_id=customer_id,
        sort=sort,
        limit=limit,
        offset=offset,
    )


@router.get("/summary", response_model=InvoiceSummary)
async def summary(
    ctx: CurrentBusiness, session: SessionDep, customer_id: uuid.UUID | None = None
) -> InvoiceSummary:
    return await svc.invoice_summary(session, ctx, customer_id)


@router.post("", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
async def create_invoice(data: InvoiceIn, ctx: CurrentBusiness, session: SessionDep) -> InvoiceOut:
    async with errors(I):
        return svc.invoice_out(await svc.create_invoice(session, ctx, data))


@router.post("/preview", response_class=HTMLResponse)
async def preview_invoice(
    data: InvoiceIn, ctx: CurrentBusiness, session: SessionDep
) -> HTMLResponse:
    async with errors(I):
        doc = await svc.preview_document(session, ctx, "invoice", data)
    return html_response(rendering.render_html("invoice", ctx.business, doc))


@router.get("/{invoice_id}", response_model=InvoiceOut)
async def get_invoice(
    invoice_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep
) -> InvoiceOut:
    async with errors(I):
        return svc.invoice_out(await svc.get_invoice(session, ctx, invoice_id))


@router.put("/{invoice_id}", response_model=InvoiceOut)
async def update_invoice(
    invoice_id: uuid.UUID, data: InvoiceIn, ctx: CurrentBusiness, session: SessionDep
) -> InvoiceOut:
    async with errors(I):
        return svc.invoice_out(await svc.update_invoice(session, ctx, invoice_id, data))


@router.delete("/{invoice_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_invoice(invoice_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> None:
    async with errors(I):
        await svc.delete_invoice(session, ctx, invoice_id)


@router.post("/{invoice_id}/send", response_model=InvoiceOut)
async def send_invoice(
    invoice_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep
) -> InvoiceOut:
    async with errors(I):
        return svc.invoice_out(await svc.send_invoice(session, ctx, invoice_id))


@router.post("/{invoice_id}/void", response_model=InvoiceOut)
async def void_invoice(
    invoice_id: uuid.UUID, data: VoidIn, ctx: BusinessAdmin, session: SessionDep
) -> InvoiceOut:
    async with errors(I):
        return svc.invoice_out(await svc.void_invoice(session, ctx, invoice_id, data.reason))


@router.post(
    "/{invoice_id}/duplicate", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED
)
async def duplicate_invoice(
    invoice_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep
) -> InvoiceOut:
    async with errors(I):
        return svc.invoice_out(await svc.duplicate_invoice(session, ctx, invoice_id))


@router.post(
    "/{invoice_id}/payments", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED
)
async def record_payment(
    invoice_id: uuid.UUID, data: PaymentIn, ctx: CurrentBusiness, session: SessionDep
) -> InvoiceOut:
    async with errors(I):
        return svc.invoice_out(await svc.record_payment(session, ctx, invoice_id, data))


@router.delete("/{invoice_id}/payments/{payment_id}", response_model=InvoiceOut)
async def delete_payment(
    invoice_id: uuid.UUID, payment_id: uuid.UUID, ctx: BusinessAdmin, session: SessionDep
) -> InvoiceOut:
    async with errors("Payment"):
        return svc.invoice_out(await svc.delete_payment(session, ctx, invoice_id, payment_id))


@router.get("/{invoice_id}/html", response_class=HTMLResponse)
async def invoice_html(
    invoice_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep
) -> HTMLResponse:
    async with errors(I):
        doc = await svc.get_invoice(session, ctx, invoice_id)
    ref = await _source_quote_number(session, doc)
    pay = await payments.pay_url_for(session, ctx.business, doc)
    return html_response(
        rendering.render_html("invoice", ctx.business, doc, source_quote_number=ref, pay_url=pay)
    )


@router.get("/{invoice_id}/pdf")
async def invoice_pdf(
    invoice_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep, download: bool = True
) -> Response:
    async with errors(I):
        doc = await svc.get_invoice(session, ctx, invoice_id)
    ref = await _source_quote_number(session, doc)
    pay = await payments.pay_url_for(session, ctx.business, doc)
    pdf = await rendering.render_pdf(
        "invoice", ctx.business, doc, source_quote_number=ref, pay_url=pay
    )
    return pdf_response(
        pdf, rendering.pdf_filename("invoice", ctx.business, doc), download=download
    )
