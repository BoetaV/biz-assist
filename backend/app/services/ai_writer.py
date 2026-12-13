"""AI Writer: proposals, letters, reminders, quotation responses and quote-from-text.

Every generated document is saved as a draft that the owner reviews and edits before using
it (CLAUDE.md §6). Context (customer, quote, invoice, template) is always loaded through the
business's tenant scope, so a crafted id can't pull another business's data into a prompt.
"""

import json
import uuid
from collections.abc import AsyncIterator
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import BusinessContext
from app.integrations import claude
from app.models import (
    AiDocument,
    AiDocumentKind,
    AiDocumentStatus,
    AiUsage,
    Customer,
    Product,
)
from app.schemas.ai import GenerateIn, QuoteFromTextOut, SuggestedLine
from app.services import audit
from app.services import documents as docs
from app.services.formatting import format_date, format_qty, format_zar

KIND_LABELS: dict[AiDocumentKind, str] = {
    AiDocumentKind.proposal: "Business proposal",
    AiDocumentKind.cover_letter: "Cover letter",
    AiDocumentKind.payment_reminder: "Payment reminder",
    AiDocumentKind.follow_up: "Quote follow-up",
    AiDocumentKind.quotation_response: "Quotation response",
    AiDocumentKind.price_increase: "Price increase notice",
    AiDocumentKind.letter: "Letter",
}
WRITER_PROMPT = "writer.v1"
QUOTE_PROMPT = "quote_from_text.v1"


class WriterError(Exception):
    def __init__(self, message: str, status_code: int = 422) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


# --- context --------------------------------------------------------------------------


async def build_prompt(
    session: AsyncSession, ctx: BusinessContext, data: GenerateIn
) -> tuple[str, str, Customer | None, str]:
    """System prompt, user prompt, the customer (if any) and a default title."""
    b = ctx.business
    customer: Customer | None = None
    if data.customer_id:
        customer = (
            await session.execute(
                select(Customer).where(
                    Customer.id == data.customer_id, Customer.business_id == ctx.business_id
                )
            )
        ).scalar_one_or_none()
        if customer is None:
            raise WriterError("Customer not found")

    quote_ctx = invoice_ctx = None
    if data.quote_id:
        try:
            q = await docs.get_quote(session, ctx, data.quote_id)
        except docs.NotFoundError:
            raise WriterError("Quote not found") from None
        customer = customer or q.customer
        quote_ctx = {
            "number": q.number,
            "issue_date": format_date(q.issue_date),
            "valid_until": format_date(q.valid_until),
            "lines": [
                {
                    "description": ln.description,
                    "qty": format_qty(ln.qty),
                    "unit": ln.unit,
                    "unit_price": format_zar(ln.unit_price),
                    "total": format_zar(ln.line_total),
                }
                for ln in q.lines
            ],
            "subtotal": format_zar(q.subtotal),
            "vat_total": format_zar(q.vat_total),
            "total": format_zar(q.total),
        }
    if data.invoice_id:
        try:
            i = await docs.get_invoice(session, ctx, data.invoice_id)
        except docs.NotFoundError:
            raise WriterError("Invoice not found") from None
        customer = customer or i.customer
        invoice_ctx = {
            "number": i.number or "draft",
            "issue_date": format_date(i.issue_date),
            "due_date": format_date(i.due_date),
            "total": format_zar(i.total),
            "amount_paid": format_zar(i.amount_paid),
            "balance": format_zar(i.balance),
            "days_overdue": docs.days_overdue(i, docs.today_sa()),
        }
    if data.kind is AiDocumentKind.payment_reminder and not invoice_ctx:
        raise WriterError("Choose the invoice this reminder is for")

    template_md = None
    if data.template_id:
        tpl = (
            await session.execute(
                select(AiDocument).where(
                    AiDocument.id == data.template_id, AiDocument.business_id == ctx.business_id
                )
            )
        ).scalar_one_or_none()
        if tpl is None:
            raise WriterError("Template not found")
        template_md = tpl.content_md[:8000]

    system = claude.render_prompt(
        f"{WRITER_PROMPT}.system.j2",
        business_name=b.trading_name or b.name,
        owner_name=ctx.user.name,
        language=data.language,
        language_name=claude.LANGUAGES[data.language],
    )
    user = claude.render_prompt(
        f"{WRITER_PROMPT}.user.j2",
        kind=data.kind.value,
        kind_label=KIND_LABELS[data.kind],
        length=data.length,
        tone=data.tone,
        channel=data.channel,
        business=b,
        customer=customer,
        quote=quote_ctx,
        invoice=invoice_ctx,
        template=template_md,
        brief=data.brief,
    )
    title = data.title or KIND_LABELS[data.kind] + (f" · {customer.name}" if customer else "")
    return system, user, customer, title[:200]


def model_for(kind: AiDocumentKind) -> tuple[str, claude.Effort]:
    """Short reminders on the fast model (CLAUDE.md §6), everything else on the default."""
    s = get_settings()
    if kind is AiDocumentKind.payment_reminder:
        return s.claude_fast_model, "low"
    return s.claude_model, "medium"


def _event(name: str, payload: dict[str, Any]) -> str:
    return f"event: {name}\ndata: {json.dumps(payload, default=str)}\n\n"


async def generate_stream(
    session: AsyncSession, ctx: BusinessContext, data: GenerateIn
) -> AsyncIterator[str]:
    """Server-sent events: `delta` {text} while writing, then `done` {document} or `error`.

    Context is built before the first byte, so validation errors become normal HTTP errors
    (the caller awaits `prepare` first); this generator only streams and saves.
    """
    system, user, customer, title = await build_prompt(session, ctx, data)
    model, effort = model_for(data.kind)
    # Pull everything we need from ORM objects now: the request's session may be closed by
    # the time the stream finishes.
    business_id, user_id = ctx.business_id, ctx.user.id
    customer_id = customer.id if customer else None
    customer_name = customer.name if customer else None
    bind = session.bind

    async def events() -> AsyncIterator[str]:
        result: claude.StreamResult | None = None
        try:
            async for item in claude.stream_text(
                system=system, user=user, model=model, effort=effort
            ):
                if isinstance(item, claude.StreamResult):
                    result = item
                else:
                    yield _event("delta", {"text": item})
        except claude.ClaudeUnavailableError as exc:
            yield _event("error", {"message": str(exc)})
            return
        assert result is not None  # noqa: S101 - stream_text always ends with a result

        async with AsyncSession(bind, expire_on_commit=False) as s:
            s.add(
                AiUsage(
                    business_id=business_id,
                    feature=f"writer.{data.kind.value}",
                    model=result.model,
                    input_tokens=result.input_tokens,
                    output_tokens=result.output_tokens,
                    request_id=result.request_id,
                )
            )
            if result.stop_reason == "refusal" or not result.text.strip():
                await s.commit()
                yield _event(
                    "error",
                    {"message": "The AI couldn't write this one. Try rephrasing your notes."},
                )
                return
            doc = AiDocument(
                business_id=business_id,
                customer_id=customer_id,
                kind=data.kind,
                status=AiDocumentStatus.draft,
                title=title,
                prompt_inputs=data.model_dump(mode="json"),
                content_md=result.text.strip(),
                model=result.model,
                created_by=user_id,
            )
            s.add(doc)
            await s.flush()
            audit.record(
                s,
                action="ai_document.generated",
                entity_type="ai_document",
                entity_id=doc.id,
                business_id=business_id,
                user_id=user_id,
                data={"kind": data.kind.value, "model": result.model},
            )
            await s.commit()
            yield _event(
                "done",
                {
                    "id": str(doc.id),
                    "title": doc.title,
                    "customer_name": customer_name,
                    "truncated": result.stop_reason == "max_tokens",
                },
            )

    return events()


# --- CRUD -----------------------------------------------------------------------------


async def get_document(
    session: AsyncSession, ctx: BusinessContext, doc_id: uuid.UUID
) -> AiDocument:
    doc = (
        await session.execute(
            select(AiDocument).where(
                AiDocument.id == doc_id, AiDocument.business_id == ctx.business_id
            )
        )
    ).scalar_one_or_none()
    if doc is None:
        raise WriterError("Document not found", 404)
    return doc


async def customer_name(session: AsyncSession, customer_id: uuid.UUID | None) -> str | None:
    if not customer_id:
        return None
    c = await session.get(Customer, customer_id)
    return c.name if c else None


async def list_documents(
    session: AsyncSession,
    ctx: BusinessContext,
    *,
    status: AiDocumentStatus | None,
    q: str | None,
) -> list[tuple[AiDocument, str | None]]:
    stmt = (
        select(AiDocument, Customer.name)
        .outerjoin(Customer, Customer.id == AiDocument.customer_id)
        .where(AiDocument.business_id == ctx.business_id)
        .order_by(AiDocument.updated_at.desc())
        .limit(200)
    )
    if status:
        stmt = stmt.where(AiDocument.status == status)
    else:
        stmt = stmt.where(AiDocument.status != AiDocumentStatus.template)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(or_(AiDocument.title.ilike(pattern), Customer.name.ilike(pattern)))
    return [(d, n) for d, n in await session.execute(stmt)]


async def update_document(
    session: AsyncSession, ctx: BusinessContext, doc_id: uuid.UUID, changes: dict[str, Any]
) -> AiDocument:
    doc = await get_document(session, ctx, doc_id)
    if changes.get("customer_id"):
        ok = (
            await session.execute(
                select(Customer.id).where(
                    Customer.id == changes["customer_id"], Customer.business_id == ctx.business_id
                )
            )
        ).first()
        if not ok:
            raise WriterError("Customer not found")
    for key, value in changes.items():
        setattr(doc, key, value)
    await session.commit()
    await session.refresh(doc)
    return doc


async def save_as_template(
    session: AsyncSession, ctx: BusinessContext, doc_id: uuid.UUID, title: str | None
) -> AiDocument:
    src = await get_document(session, ctx, doc_id)
    tpl = AiDocument(
        business_id=ctx.business_id,
        customer_id=None,
        kind=src.kind,
        status=AiDocumentStatus.template,
        title=(title or f"{src.title} (template)")[:200],
        prompt_inputs={
            k: v
            for k, v in src.prompt_inputs.items()
            if k in ("kind", "tone", "language", "length", "channel")
        },
        content_md=src.content_md,
        model=src.model,
        created_by=ctx.user.id,
    )
    session.add(tpl)
    await session.commit()
    await session.refresh(tpl)
    return tpl


async def from_template(
    session: AsyncSession, ctx: BusinessContext, template_id: uuid.UUID
) -> AiDocument:
    """Start a new draft from a template's text (no AI call)."""
    tpl = await get_document(session, ctx, template_id)
    if tpl.status is not AiDocumentStatus.template:
        raise WriterError("That document isn't a template")
    doc = AiDocument(
        business_id=ctx.business_id,
        kind=tpl.kind,
        status=AiDocumentStatus.draft,
        title=tpl.title.removesuffix(" (template)"),
        prompt_inputs={"template_id": str(tpl.id)},
        content_md=tpl.content_md,
        created_by=ctx.user.id,
    )
    session.add(doc)
    await session.commit()
    await session.refresh(doc)
    return doc


# --- quote from text ------------------------------------------------------------------


class _Suggestion(BaseModel):
    product_id: str | None
    description: str
    qty: float
    unit: str | None


class _Suggestions(BaseModel):
    lines: list[_Suggestion]
    assumptions: list[str]


QUOTE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "lines": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "product_id": {"type": ["string", "null"]},
                    "description": {"type": "string"},
                    "qty": {"type": "number"},
                    "unit": {"type": ["string", "null"]},
                },
                "required": ["product_id", "description", "qty", "unit"],
                "additionalProperties": False,
            },
        },
        "assumptions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["lines", "assumptions"],
    "additionalProperties": False,
}


async def quote_from_text(
    session: AsyncSession, ctx: BusinessContext, text: str
) -> QuoteFromTextOut:
    products = list(
        (
            await session.execute(
                select(Product)
                .where(Product.business_id == ctx.business_id, Product.active.is_(True))
                .order_by(Product.name)
                .limit(200)
            )
        ).scalars()
    )
    by_id = {str(p.id): p for p in products}
    try:
        completion = await claude.structured_completion(
            session,
            business_id=ctx.business_id,
            feature="quote_from_text",
            system=claude.render_prompt(f"{QUOTE_PROMPT}.system.j2"),
            user=claude.render_prompt(f"{QUOTE_PROMPT}.user.j2", products=products, text=text),
            schema=QUOTE_SCHEMA,
            effort="medium",
        )
        await session.commit()  # keep the usage row even if parsing fails below
        parsed = _Suggestions.model_validate(completion.data)
    except claude.ClaudeUnavailableError as exc:
        await session.commit()
        raise WriterError(str(exc), 503) from None
    except ValidationError:
        raise WriterError(
            "The AI's answer couldn't be used. Try describing the job again.", 502
        ) from None

    lines: list[SuggestedLine] = []
    used: set[str] = set()
    for s in parsed.lines[:50]:
        try:
            qty = Decimal(str(s.qty)).quantize(Decimal("0.001"))
        except InvalidOperation:
            continue
        if qty <= 0:
            qty = Decimal(1)
        product = by_id.get(s.product_id or "")
        if product and str(product.id) not in used:
            # Prices only ever come from the owner's own catalogue, never from the model.
            used.add(str(product.id))
            lines.append(
                SuggestedLine(
                    product_id=product.id,
                    description=s.description.strip() or product.name,
                    qty=qty,
                    unit=product.unit if product.unit != "each" else s.unit,
                    unit_price=product.unit_price,
                    vat_applicable=product.vat_applicable,
                )
            )
        elif s.description.strip():
            lines.append(
                SuggestedLine(
                    product_id=None,
                    description=s.description.strip()[:2000],
                    qty=qty,
                    unit=(s.unit.strip()[:20] or None) if s.unit else None,
                    unit_price=None,
                    vat_applicable=True,
                )
            )
    return QuoteFromTextOut(lines=lines, assumptions=[a[:300] for a in parsed.assumptions[:10]])
