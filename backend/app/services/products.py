import uuid
from typing import Any, Literal

from pydantic import ValidationError
from sqlalchemy import ColumnElement, Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import BusinessContext
from app.models import Product
from app.schemas.common import ImportResult, ImportRowError, Page
from app.schemas.product import ProductCreate, ProductOut, ProductUpdate
from app.services import audit
from app.services.csv_import import aliases, parse_csv, validation_errors
from app.services.parsing import parse_bool

ProductStatus = Literal["active", "archived", "all"]
ProductSort = Literal["name", "-name", "unit_price", "-unit_price", "-created_at"]

_SORT: dict[str, ColumnElement[Any]] = {
    "name": Product.name.asc(),
    "-name": Product.name.desc(),
    "unit_price": Product.unit_price.asc(),
    "-unit_price": Product.unit_price.desc(),
    "-created_at": Product.created_at.desc(),
}


class ProductNotFoundError(Exception):
    pass


def _scoped(ctx: BusinessContext) -> Select[Product]:
    return select(Product).where(Product.business_id == ctx.business_id)


async def list_products(
    session: AsyncSession,
    ctx: BusinessContext,
    *,
    q: str | None,
    status: ProductStatus,
    sort: ProductSort,
    limit: int,
    offset: int,
) -> Page[ProductOut]:
    stmt = _scoped(ctx)
    if status != "all":
        stmt = stmt.where(Product.active.is_(status == "active"))
    if q and q.strip():
        escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        stmt = stmt.where(
            or_(
                Product.name.ilike(pattern, escape="\\"),
                Product.description.ilike(pattern, escape="\\"),
            )
        )
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        await session.execute(stmt.order_by(_SORT[sort], Product.id).limit(limit).offset(offset))
    ).scalars()
    return Page[ProductOut](
        items=[ProductOut.model_validate(p) for p in rows],
        total=int(total),
        limit=limit,
        offset=offset,
    )


async def get_product(
    session: AsyncSession, ctx: BusinessContext, product_id: uuid.UUID
) -> Product:
    product = (
        await session.execute(_scoped(ctx).where(Product.id == product_id))
    ).scalar_one_or_none()
    if product is None:
        raise ProductNotFoundError
    return product


async def create_product(
    session: AsyncSession, ctx: BusinessContext, data: ProductCreate
) -> Product:
    product = Product(business_id=ctx.business_id, **data.model_dump())
    session.add(product)
    await session.flush()
    audit.record(
        session,
        action="product.created",
        entity_type="product",
        entity_id=product.id,
        business_id=ctx.business_id,
        user_id=ctx.user.id,
    )
    await session.commit()
    await session.refresh(product)
    return product


async def update_product(
    session: AsyncSession, ctx: BusinessContext, product_id: uuid.UUID, data: ProductUpdate
) -> Product:
    product = await get_product(session, ctx, product_id)
    # Every product field is required, so an explicit null means "leave it".
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}
    if "description" in data.model_fields_set and data.description is None:
        changes["description"] = None
    for field, value in changes.items():
        setattr(product, field, value)
    audit.record(
        session,
        action="product.updated",
        entity_type="product",
        entity_id=product.id,
        business_id=ctx.business_id,
        user_id=ctx.user.id,
        data={"fields": sorted(changes)},
    )
    await session.commit()
    await session.refresh(product)
    return product


async def delete_product(
    session: AsyncSession, ctx: BusinessContext, product_id: uuid.UUID
) -> None:
    product = await get_product(session, ctx, product_id)
    await session.delete(product)
    audit.record(
        session,
        action="product.deleted",
        entity_type="product",
        entity_id=product_id,
        business_id=ctx.business_id,
        user_id=ctx.user.id,
        data={"name": product.name},
    )
    await session.commit()


# --- CSV import -----------------------------------------------------------------------

PRODUCT_ALIASES = {
    "name": aliases(
        "name", "product", "product name", "item", "item name", "service", "service name", "title"
    ),
    "description": aliases("description", "details", "item description", "long description"),
    "unit": aliases("unit", "uom", "unit of measure", "units"),
    "unit_price": aliases(
        "price",
        "unit price",
        "rate",
        "selling price",
        "sell price",
        "price excl vat",
        "price excl",
        "amount",
    ),
    "vat_applicable": aliases("vat", "vatable", "taxable", "vat applicable", "tax"),
}


async def import_products(
    session: AsyncSession, ctx: BusinessContext, data: bytes, *, dry_run: bool
) -> ImportResult:
    parsed = parse_csv(data, PRODUCT_ALIASES, required={"name", "unit_price"})

    existing = await session.execute(
        select(Product.name).where(Product.business_id == ctx.business_id)
    )
    seen = {" ".join(n.lower().split()) for n in existing.scalars()}

    errors: list[ImportRowError] = []
    valid: list[ProductCreate] = []
    duplicates = 0
    for row_no, raw in parsed.rows:
        values: dict[str, Any] = dict(raw)
        if "vat_applicable" in values:
            try:
                values["vat_applicable"] = parse_bool(values["vat_applicable"], default=True)
            except ValueError as exc:
                errors.append(ImportRowError(row=row_no, field="vat_applicable", message=str(exc)))
                continue
        if not values.get("unit_price"):
            errors.append(
                ImportRowError(row=row_no, field="unit_price", message="Price is required")
            )
            continue
        try:
            item = ProductCreate.model_validate(values)
        except ValidationError as exc:
            errors.extend(validation_errors(row_no, exc))
            continue
        key = " ".join(item.name.lower().split())
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        valid.append(item)

    created = 0
    if not dry_run and valid:
        session.add_all(Product(business_id=ctx.business_id, **v.model_dump()) for v in valid)
        audit.record(
            session,
            action="product.imported",
            entity_type="product",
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
        preview=[v.model_dump(mode="json") for v in valid[:5]],
    )
