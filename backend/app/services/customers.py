import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import ValidationError
from sqlalchemy import ColumnElement, Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import BusinessContext
from app.models import Customer, DeliveryNote, WhatsAppMessage
from app.schemas.common import ImportResult, ImportRowError, Page
from app.schemas.customer import CustomerCreate, CustomerOut, CustomerUpdate
from app.services import audit
from app.services.csv_import import aliases, parse_csv, validation_errors
from app.services.parsing import split_tags

CustomerSort = Literal["name", "-name", "created_at", "-created_at"]

_SORT: dict[str, ColumnElement[Any]] = {
    "name": Customer.name.asc(),
    "-name": Customer.name.desc(),
    "created_at": Customer.created_at.asc(),
    "-created_at": Customer.created_at.desc(),
}


class CustomerNotFoundError(Exception):
    pass


class CustomerHasDocumentsError(Exception):
    pass


def _scoped(ctx: BusinessContext) -> Select[Customer]:
    return select(Customer).where(Customer.business_id == ctx.business_id)


def _escape_like(q: str) -> str:
    return q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def list_customers(
    session: AsyncSession,
    ctx: BusinessContext,
    *,
    q: str | None,
    tag: str | None,
    sort: CustomerSort,
    limit: int,
    offset: int,
) -> Page[CustomerOut]:
    stmt = _scoped(ctx)
    if q and q.strip():
        pattern = f"%{_escape_like(q.strip())}%"
        digits = "".join(ch for ch in q if ch.isdigit())
        conditions: list[ColumnElement[bool]] = [
            Customer.name.ilike(pattern, escape="\\"),
            Customer.contact_person.ilike(pattern, escape="\\"),
            Customer.email.ilike(pattern, escape="\\"),
        ]
        if len(digits) >= 3:
            # "082 123" should find +27821234567: match on the significant digits.
            conditions.append(Customer.phone_whatsapp.contains(digits.lstrip("0")))
        stmt = stmt.where(or_(*conditions))

    stmt = stmt.order_by(_SORT[sort], Customer.id)

    if not tag:
        total = (
            await session.execute(select(func.count()).select_from(stmt.order_by(None).subquery()))
        ).scalar_one()
        rows = list((await session.execute(stmt.limit(limit).offset(offset))).scalars())
    else:
        # Tag filtering in Python keeps this portable (JSONB on PG, JSON in tests). Fine for
        # small-business customer counts; switch to JSONB containment (@>) if that changes.
        wanted = tag.lower()
        matches = [
            c
            for c in (await session.execute(stmt)).scalars()
            if wanted in (t.lower() for t in c.tags)
        ]
        total, rows = len(matches), matches[offset : offset + limit]

    return Page[CustomerOut](
        items=[CustomerOut.model_validate(c) for c in rows],
        total=int(total),
        limit=limit,
        offset=offset,
    )


async def list_tags(session: AsyncSession, ctx: BusinessContext) -> list[str]:
    stmt = select(Customer.tags).where(Customer.business_id == ctx.business_id)
    seen: dict[str, str] = {}
    for tags in (await session.execute(stmt)).scalars():
        for t in tags or []:
            seen.setdefault(t.lower(), t)
    return sorted(seen.values(), key=str.lower)


async def get_customer(
    session: AsyncSession, ctx: BusinessContext, customer_id: uuid.UUID
) -> Customer:
    customer = (
        await session.execute(_scoped(ctx).where(Customer.id == customer_id))
    ).scalar_one_or_none()
    if customer is None:
        raise CustomerNotFoundError
    return customer


async def create_customer(
    session: AsyncSession, ctx: BusinessContext, data: CustomerCreate
) -> Customer:
    customer = Customer(business_id=ctx.business_id, **data.model_dump())
    if data.whatsapp_opt_in:
        customer.whatsapp_opt_in_at = datetime.now(UTC)
    session.add(customer)
    await session.flush()
    audit.record(
        session,
        action="customer.created",
        entity_type="customer",
        entity_id=customer.id,
        business_id=ctx.business_id,
        user_id=ctx.user.id,
    )
    await session.commit()
    await session.refresh(customer)
    return customer


async def update_customer(
    session: AsyncSession, ctx: BusinessContext, customer_id: uuid.UUID, data: CustomerUpdate
) -> Customer:
    customer = await get_customer(session, ctx, customer_id)
    changes = data.model_dump(exclude_unset=True)
    if changes.get("name", "") is None:
        del changes["name"]
    if changes.get("tags", []) is None:
        changes["tags"] = []
    if changes.get("whatsapp_opt_in") is None:
        changes.pop("whatsapp_opt_in", None)

    if "whatsapp_opt_in" in changes and changes["whatsapp_opt_in"] != customer.whatsapp_opt_in:
        customer.whatsapp_opt_in_at = datetime.now(UTC) if changes["whatsapp_opt_in"] else None
        # The owner records renewed agreement (e.g. the customer asked in person): that
        # supersedes an earlier STOP, and the audit log keeps the override.
        overrides_stop = bool(changes["whatsapp_opt_in"] and customer.whatsapp_opted_out_at)
        if changes["whatsapp_opt_in"]:
            customer.whatsapp_opted_out_at = None
        audit.record(
            session,
            action="customer.whatsapp_opt_in_changed",
            entity_type="customer",
            entity_id=customer.id,
            business_id=ctx.business_id,
            user_id=ctx.user.id,
            data={"opt_in": changes["whatsapp_opt_in"], "overrides_stop": overrides_stop},
        )
    for field, value in changes.items():
        setattr(customer, field, value)

    audit.record(
        session,
        action="customer.updated",
        entity_type="customer",
        entity_id=customer.id,
        business_id=ctx.business_id,
        user_id=ctx.user.id,
        data={"fields": sorted(changes)},
    )
    await session.commit()
    await session.refresh(customer)
    return customer


async def delete_customer(
    session: AsyncSession, ctx: BusinessContext, customer_id: uuid.UUID
) -> None:
    """POPIA erasure. The audit entry keeps only the id, never the personal data."""
    from app.services.documents import customer_has_documents

    customer = await get_customer(session, ctx, customer_id)
    if await customer_has_documents(session, customer.id):
        raise CustomerHasDocumentsError
    await session.delete(customer)
    audit.record(
        session,
        action="customer.deleted",
        entity_type="customer",
        entity_id=customer_id,
        business_id=ctx.business_id,
        user_id=ctx.user.id,
    )
    await session.commit()


async def export_customer(
    session: AsyncSession, ctx: BusinessContext, customer_id: uuid.UUID
) -> dict[str, Any]:
    """POPIA access request: everything we hold about this customer."""
    customer = await get_customer(session, ctx, customer_id)
    messages = (
        await session.execute(
            select(WhatsAppMessage)
            .where(
                WhatsAppMessage.business_id == ctx.business_id,
                WhatsAppMessage.customer_id == customer_id,
            )
            .order_by(WhatsAppMessage.created_at)
        )
    ).scalars()
    deliveries = (
        await session.execute(
            select(DeliveryNote)
            .where(
                DeliveryNote.business_id == ctx.business_id,
                DeliveryNote.customer_id == customer_id,
            )
            .order_by(DeliveryNote.created_at)
        )
    ).scalars()
    audit.record(
        session,
        action="customer.exported",
        entity_type="customer",
        entity_id=customer_id,
        business_id=ctx.business_id,
        user_id=ctx.user.id,
    )
    await session.commit()
    return {
        "exported_at": datetime.now(UTC).isoformat(),
        "business": ctx.business.name,
        "customer": CustomerOut.model_validate(customer).model_dump(mode="json"),
        "whatsapp_messages": [
            {
                "direction": m.direction.value,
                "at": m.created_at.isoformat(),
                "status": m.status.value,
                "body": m.body,
                "document": m.doc_label,
            }
            for m in messages
        ],
        "deliveries": [
            {
                "number": d.number,
                "status": d.status.value,
                "address": d.deliver_to,
                "signed_by": d.signed_by_name,
                "delivered_at": d.delivered_at.isoformat() if d.delivered_at else None,
                "location": [str(d.gps_lat), str(d.gps_lng)] if d.gps_lat is not None else None,
            }
            for d in deliveries
        ],
    }


# --- CSV import -----------------------------------------------------------------------

CUSTOMER_ALIASES = {
    "name": aliases(
        "name",
        "customer",
        "customer name",
        "client",
        "client name",
        "company",
        "company name",
        "business name",
        "account name",
        "debtor",
    ),
    "contact_person": aliases("contact", "contact person", "contact name", "attention"),
    "email": aliases("email", "e-mail", "email address", "e mail"),
    "phone_whatsapp": aliases(
        "phone",
        "mobile",
        "cell",
        "cellphone",
        "cell phone",
        "whatsapp",
        "phone number",
        "mobile number",
        "tel",
        "telephone",
        "contact number",
    ),
    "address": aliases("address", "physical address", "street address", "postal address"),
    "vat_no": aliases("vat", "vat no", "vat number", "vat reg no", "tax number"),
    "tags": aliases("tags", "tag", "category", "group"),
    "notes": aliases("notes", "note", "comments", "comment"),
    "credit_limit": aliases("credit limit", "limit"),
}


def _dup_key(name: str, email: str | None) -> str:
    return f"e:{email.lower()}" if email else f"n:{' '.join(name.lower().split())}"


async def import_customers(
    session: AsyncSession, ctx: BusinessContext, data: bytes, *, dry_run: bool
) -> ImportResult:
    parsed = parse_csv(data, CUSTOMER_ALIASES, required={"name"})

    existing = await session.execute(
        select(Customer.name, Customer.email).where(Customer.business_id == ctx.business_id)
    )
    seen = {_dup_key(n, e) for n, e in existing}

    errors: list[ImportRowError] = []
    valid: list[CustomerCreate] = []
    duplicates = 0
    for row_no, raw in parsed.rows:
        values: dict[str, Any] = dict(raw)
        if "tags" in values:
            values["tags"] = split_tags(values["tags"])
        try:
            item = CustomerCreate.model_validate(values)
        except ValidationError as exc:
            errors.extend(validation_errors(row_no, exc))
            continue
        key = _dup_key(item.name, item.email)
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        valid.append(item)

    created = 0
    if not dry_run and valid:
        # Imported contacts have not opted in to WhatsApp (POPIA): opt-in is never imported.
        session.add_all(
            Customer(business_id=ctx.business_id, **{**v.model_dump(), "whatsapp_opt_in": False})
            for v in valid
        )
        audit.record(
            session,
            action="customer.imported",
            entity_type="customer",
            business_id=ctx.business_id,
            user_id=ctx.user.id,
            data={"count": len(valid)},
        )
        await session.commit()
        created = len(valid)

    return ImportResult(
        dry_run=dry_run,
        total_rows=len(parsed.rows),
        valid=len(valid),
        created=created,
        duplicates=duplicates,
        errors=errors[:200],
        unmapped_columns=parsed.unmapped_columns,
        preview=[v.model_dump(mode="json", exclude={"whatsapp_opt_in"}) for v in valid[:5]],
    )
