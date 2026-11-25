import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, UploadFile, status

from app.core.deps import BusinessAdmin, CurrentBusiness, SessionDep
from app.models import Product
from app.schemas.common import ImportResult, Page
from app.schemas.product import ProductCreate, ProductOut, ProductUpdate
from app.services import products as service
from app.services.csv_import import MAX_IMPORT_BYTES, CsvImportError

router = APIRouter(prefix="/products", tags=["products"])

_NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")


@router.get("", response_model=Page[ProductOut])
async def list_products(
    ctx: CurrentBusiness,
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    status_: Annotated[service.ProductStatus, Query(alias="status")] = "active",
    sort: service.ProductSort = "name",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[ProductOut]:
    return await service.list_products(
        session, ctx, q=q, status=status_, sort=sort, limit=limit, offset=offset
    )


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
async def create_product(data: ProductCreate, ctx: CurrentBusiness, session: SessionDep) -> Product:
    return await service.create_product(session, ctx, data)


@router.post("/import", response_model=ImportResult)
async def import_products(
    file: UploadFile, ctx: CurrentBusiness, session: SessionDep, dry_run: bool = True
) -> ImportResult:
    data = await file.read(MAX_IMPORT_BYTES + 1)
    try:
        return await service.import_products(session, ctx, data, dry_run=dry_run)
    except CsvImportError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("/{product_id}", response_model=ProductOut)
async def get_product(product_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> Product:
    try:
        return await service.get_product(session, ctx, product_id)
    except service.ProductNotFoundError:
        raise _NOT_FOUND from None


@router.patch("/{product_id}", response_model=ProductOut)
async def update_product(
    product_id: uuid.UUID, data: ProductUpdate, ctx: CurrentBusiness, session: SessionDep
) -> Product:
    try:
        return await service.update_product(session, ctx, product_id, data)
    except service.ProductNotFoundError:
        raise _NOT_FOUND from None


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product(product_id: uuid.UUID, ctx: BusinessAdmin, session: SessionDep) -> None:
    try:
        await service.delete_product(session, ctx, product_id)
    except service.ProductNotFoundError:
        raise _NOT_FOUND from None
