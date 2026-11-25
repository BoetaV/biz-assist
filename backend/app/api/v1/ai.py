import re
import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status
from fastapi.responses import HTMLResponse, StreamingResponse

from app.api.v1._documents import html_response, pdf_response
from app.core.config import get_settings
from app.core.deps import CurrentBusiness, SessionDep
from app.models import AiDocument, AiDocumentStatus, Customer
from app.schemas.ai import (
    AiDocumentListItem,
    AiDocumentOut,
    AiDocumentUpdate,
    AiStatusOut,
    GenerateIn,
    QuoteFromTextIn,
    QuoteFromTextOut,
    RenderIn,
)
from app.services import ai_export, plans
from app.services import ai_writer as svc
from app.services.documents import today_sa

router = APIRouter(prefix="/ai", tags=["ai"])

_NOT_CONFIGURED = HTTPException(
    status.HTTP_503_SERVICE_UNAVAILABLE,
    "AI features aren't set up yet: add ANTHROPIC_API_KEY to the server's environment.",
)


def _require_ai() -> None:
    if not get_settings().claude_enabled:
        raise _NOT_CONFIGURED


async def _out(session: SessionDep, doc: AiDocument) -> AiDocumentOut:
    out = AiDocumentOut.model_validate(doc)
    out.customer_name = await svc.customer_name(session, doc.customer_id)
    return out


async def _get(session: SessionDep, ctx: CurrentBusiness, doc_id: uuid.UUID) -> AiDocument:
    try:
        return await svc.get_document(session, ctx, doc_id)
    except svc.WriterError as exc:
        raise HTTPException(exc.status_code, exc.message) from None


@router.get("/status", response_model=AiStatusOut)
async def ai_status(ctx: CurrentBusiness) -> AiStatusOut:
    s = get_settings()
    return AiStatusOut(
        enabled=s.claude_enabled, model=s.claude_model, fast_model=s.claude_fast_model
    )


@router.post("/generate")
async def generate(
    data: GenerateIn, ctx: CurrentBusiness, session: SessionDep
) -> StreamingResponse:
    """Stream a new document as server-sent events: `delta`, then `done` or `error`."""
    _require_ai()
    await plans.check_quota(session, ctx.business, "ai")
    try:
        events = await svc.generate_stream(session, ctx, data)
    except svc.WriterError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    return StreamingResponse(
        events,
        media_type="text/event-stream",
        # No caching or proxy buffering: the owner should see words as they're written.
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


@router.get("/documents", response_model=list[AiDocumentListItem])
async def list_documents(
    ctx: CurrentBusiness,
    session: SessionDep,
    status_: Annotated[AiDocumentStatus | None, Query(alias="status")] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> list[AiDocumentListItem]:
    rows = await svc.list_documents(session, ctx, status=status_, q=q)
    return [
        AiDocumentListItem(
            id=d.id,
            kind=d.kind,
            status=d.status,
            title=d.title,
            customer_name=name,
            updated_at=d.updated_at,
        )
        for d, name in rows
    ]


@router.get("/documents/{doc_id}", response_model=AiDocumentOut)
async def get_document(
    doc_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep
) -> AiDocumentOut:
    return await _out(session, await _get(session, ctx, doc_id))


@router.patch("/documents/{doc_id}", response_model=AiDocumentOut)
async def update_document(
    doc_id: uuid.UUID, data: AiDocumentUpdate, ctx: CurrentBusiness, session: SessionDep
) -> AiDocumentOut:
    changes = data.model_dump(exclude_unset=True)
    changes = {k: v for k, v in changes.items() if v is not None or k == "customer_id"}
    try:
        doc = await svc.update_document(session, ctx, doc_id, changes)
    except svc.WriterError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    return await _out(session, doc)


@router.delete("/documents/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(doc_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> None:
    doc = await _get(session, ctx, doc_id)
    await session.delete(doc)
    await session.commit()


@router.post(
    "/documents/{doc_id}/template",
    response_model=AiDocumentOut,
    status_code=status.HTTP_201_CREATED,
)
async def save_as_template(
    doc_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep, title: str | None = None
) -> AiDocumentOut:
    try:
        return await _out(session, await svc.save_as_template(session, ctx, doc_id, title))
    except svc.WriterError as exc:
        raise HTTPException(exc.status_code, exc.message) from None


@router.post(
    "/templates/{template_id}/use",
    response_model=AiDocumentOut,
    status_code=status.HTTP_201_CREATED,
)
async def use_template(
    template_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep
) -> AiDocumentOut:
    try:
        return await _out(session, await svc.from_template(session, ctx, template_id))
    except svc.WriterError as exc:
        raise HTTPException(exc.status_code, exc.message) from None


async def _customer(
    session: SessionDep, ctx: CurrentBusiness, customer_id: uuid.UUID | None
) -> Customer | None:
    if not customer_id:
        return None
    c = await session.get(Customer, customer_id)
    return c if c and c.business_id == ctx.business_id else None


@router.post("/render", response_class=HTMLResponse)
async def render(data: RenderIn, ctx: CurrentBusiness, session: SessionDep) -> HTMLResponse:
    customer = await _customer(session, ctx, data.customer_id)
    return html_response(
        ai_export.render_html(ctx.business, data.title, data.content_md, customer, today_sa())
    )


def _filename(doc: AiDocument, ext: str) -> str:
    return (re.sub(r"[^\w-]+", "-", doc.title).strip("-")[:60] or "document") + f".{ext}"


@router.get("/documents/{doc_id}/pdf")
async def document_pdf(
    doc_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep, download: bool = True
) -> Response:
    import asyncio

    doc = await _get(session, ctx, doc_id)
    customer = await _customer(session, ctx, doc.customer_id)
    pdf = await asyncio.to_thread(
        ai_export.render_pdf, ctx.business, doc.title, doc.content_md, customer, today_sa()
    )
    return pdf_response(pdf, _filename(doc, "pdf"), download=download)


@router.get("/documents/{doc_id}/docx")
async def document_docx(doc_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> Response:
    doc = await _get(session, ctx, doc_id)
    customer = await _customer(session, ctx, doc.customer_id)
    data = ai_export.render_docx(ctx.business, doc.title, doc.content_md, customer, today_sa())
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{_filename(doc, "docx")}"'},
    )


@router.post("/quote-from-text", response_model=QuoteFromTextOut)
async def quote_from_text(
    data: QuoteFromTextIn, ctx: CurrentBusiness, session: SessionDep
) -> QuoteFromTextOut:
    _require_ai()
    await plans.check_quota(session, ctx.business, "ai")
    try:
        return await svc.quote_from_text(session, ctx, data.text)
    except svc.WriterError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
