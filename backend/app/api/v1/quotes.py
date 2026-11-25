import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status
from fastapi.responses import HTMLResponse

from app.api.v1._documents import errors, html_response, pdf_response
from app.core.deps import CurrentBusiness, SessionDep
from app.schemas.common import Page
from app.schemas.document import InvoiceOut, QuoteIn, QuoteListItem, QuoteOut, QuoteStatusFilter
from app.services import documents as svc
from app.services import rendering

router = APIRouter(prefix="/quotes", tags=["quotes"])
Q = "Quote"


@router.get("", response_model=Page[QuoteListItem])
async def list_quotes(
    ctx: CurrentBusiness,
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    status_: Annotated[QuoteStatusFilter | None, Query(alias="status")] = None,
    customer_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[QuoteListItem]:
    return await svc.list_quotes(
        session, ctx, q=q, status=status_, customer_id=customer_id, limit=limit, offset=offset
    )


@router.post("", response_model=QuoteOut, status_code=status.HTTP_201_CREATED)
async def create_quote(data: QuoteIn, ctx: CurrentBusiness, session: SessionDep) -> QuoteOut:
    async with errors(Q):
        return svc.quote_out(await svc.create_quote(session, ctx, data))


@router.post("/preview", response_class=HTMLResponse)
async def preview_quote(data: QuoteIn, ctx: CurrentBusiness, session: SessionDep) -> HTMLResponse:
    """Render unsaved editor content exactly as the PDF will look."""
    async with errors(Q):
        doc = await svc.preview_document(session, ctx, "quote", data)
    return html_response(rendering.render_html("quote", ctx.business, doc))


@router.get("/{quote_id}", response_model=QuoteOut)
async def get_quote(quote_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> QuoteOut:
    async with errors(Q):
        return svc.quote_out(await svc.get_quote(session, ctx, quote_id))


@router.put("/{quote_id}", response_model=QuoteOut)
async def update_quote(
    quote_id: uuid.UUID, data: QuoteIn, ctx: CurrentBusiness, session: SessionDep
) -> QuoteOut:
    async with errors(Q):
        return svc.quote_out(await svc.update_quote(session, ctx, quote_id, data))


@router.delete("/{quote_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_quote(quote_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> None:
    async with errors(Q):
        await svc.delete_quote(session, ctx, quote_id)


@router.post("/{quote_id}/send", response_model=QuoteOut)
async def send_quote(quote_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> QuoteOut:
    async with errors(Q):
        return svc.quote_out(await svc.send_quote(session, ctx, quote_id))


@router.post("/{quote_id}/accept", response_model=QuoteOut)
async def accept_quote(quote_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> QuoteOut:
    async with errors(Q):
        return svc.quote_out(await svc.set_quote_outcome(session, ctx, quote_id, "accepted"))


@router.post("/{quote_id}/decline", response_model=QuoteOut)
async def decline_quote(quote_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> QuoteOut:
    async with errors(Q):
        return svc.quote_out(await svc.set_quote_outcome(session, ctx, quote_id, "declined"))


@router.post("/{quote_id}/convert", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
async def convert_quote(
    quote_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep
) -> InvoiceOut:
    async with errors(Q):
        return svc.invoice_out(await svc.convert_quote(session, ctx, quote_id))


@router.post("/{quote_id}/duplicate", response_model=QuoteOut, status_code=status.HTTP_201_CREATED)
async def duplicate_quote(
    quote_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep
) -> QuoteOut:
    async with errors(Q):
        return svc.quote_out(await svc.duplicate_quote(session, ctx, quote_id))


@router.get("/{quote_id}/html", response_class=HTMLResponse)
async def quote_html(
    quote_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep
) -> HTMLResponse:
    async with errors(Q):
        doc = await svc.get_quote(session, ctx, quote_id)
    return html_response(rendering.render_html("quote", ctx.business, doc))


@router.get("/{quote_id}/pdf")
async def quote_pdf(
    quote_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep, download: bool = True
) -> Response:
    async with errors(Q):
        doc = await svc.get_quote(session, ctx, quote_id)
    pdf = await rendering.render_pdf("quote", ctx.business, doc)
    return pdf_response(pdf, rendering.pdf_filename("quote", ctx.business, doc), download=download)
