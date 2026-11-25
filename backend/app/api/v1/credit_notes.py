import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status
from fastapi.responses import HTMLResponse

from app.api.v1._documents import errors, html_response, pdf_response
from app.core.deps import BusinessAdmin, CurrentBusiness, SessionDep
from app.schemas.common import Page
from app.schemas.document import CreditNoteIn, CreditNoteListItem, CreditNoteOut
from app.services import credit_notes as svc
from app.services import rendering

router = APIRouter(tags=["credit notes"])
CN = "Credit note"


@router.post(
    "/invoices/{invoice_id}/credit-notes",
    response_model=CreditNoteOut,
    status_code=status.HTTP_201_CREATED,
)
async def issue(
    invoice_id: uuid.UUID, data: CreditNoteIn, ctx: BusinessAdmin, session: SessionDep
) -> CreditNoteOut:
    """Owner/admin only: a credit note reduces revenue and what the customer owes."""
    async with errors("Invoice"):
        return svc.credit_note_out(await svc.issue_credit_note(session, ctx, invoice_id, data))


@router.get("/credit-notes", response_model=Page[CreditNoteListItem])
async def list_credit_notes(
    ctx: CurrentBusiness,
    session: SessionDep,
    customer_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[CreditNoteListItem]:
    return await svc.list_credit_notes(
        session, ctx, customer_id=customer_id, limit=limit, offset=offset
    )


@router.get("/credit-notes/{credit_note_id}", response_model=CreditNoteOut)
async def get(
    credit_note_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep
) -> CreditNoteOut:
    async with errors(CN):
        return svc.credit_note_out(await svc.get_credit_note(session, ctx, credit_note_id))


@router.get("/credit-notes/{credit_note_id}/html", response_class=HTMLResponse)
async def html(
    credit_note_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep
) -> HTMLResponse:
    async with errors(CN):
        cn = await svc.get_credit_note(session, ctx, credit_note_id)
    return html_response(rendering.render_html("credit_note", ctx.business, cn))


@router.get("/credit-notes/{credit_note_id}/pdf")
async def pdf(
    credit_note_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep, download: bool = True
) -> Response:
    async with errors(CN):
        cn = await svc.get_credit_note(session, ctx, credit_note_id)
    data = await rendering.render_pdf("credit_note", ctx.business, cn)
    return pdf_response(
        data, rendering.pdf_filename("credit_note", ctx.business, cn), download=download
    )
