import uuid
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, UploadFile, status

from app.core.deps import BusinessAdmin, CurrentBusiness, SessionDep
from app.models import Customer
from app.schemas.common import ImportResult, Page
from app.schemas.customer import CustomerCreate, CustomerOut, CustomerUpdate
from app.services import customers as service
from app.services.csv_import import MAX_IMPORT_BYTES, CsvImportError

router = APIRouter(prefix="/customers", tags=["customers"])

_NOT_FOUND = HTTPException(status.HTTP_404_NOT_FOUND, "Customer not found")


@router.get("", response_model=Page[CustomerOut])
async def list_customers(
    ctx: CurrentBusiness,
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    tag: Annotated[str | None, Query(max_length=40)] = None,
    sort: service.CustomerSort = "name",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Page[CustomerOut]:
    return await service.list_customers(
        session, ctx, q=q, tag=tag, sort=sort, limit=limit, offset=offset
    )


@router.get("/tags", response_model=list[str])
async def list_tags(ctx: CurrentBusiness, session: SessionDep) -> list[str]:
    return await service.list_tags(session, ctx)


@router.post("", response_model=CustomerOut, status_code=status.HTTP_201_CREATED)
async def create_customer(
    data: CustomerCreate, ctx: CurrentBusiness, session: SessionDep
) -> Customer:
    return await service.create_customer(session, ctx, data)


@router.post("/import", response_model=ImportResult)
async def import_customers(
    file: UploadFile, ctx: CurrentBusiness, session: SessionDep, dry_run: bool = True
) -> ImportResult:
    data = await file.read(MAX_IMPORT_BYTES + 1)
    try:
        return await service.import_customers(session, ctx, data, dry_run=dry_run)
    except CsvImportError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("/{customer_id}", response_model=CustomerOut)
async def get_customer(
    customer_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep
) -> Customer:
    try:
        return await service.get_customer(session, ctx, customer_id)
    except service.CustomerNotFoundError:
        raise _NOT_FOUND from None


@router.patch("/{customer_id}", response_model=CustomerOut)
async def update_customer(
    customer_id: uuid.UUID, data: CustomerUpdate, ctx: CurrentBusiness, session: SessionDep
) -> Customer:
    try:
        return await service.update_customer(session, ctx, customer_id, data)
    except service.CustomerNotFoundError:
        raise _NOT_FOUND from None


@router.delete("/{customer_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_customer(customer_id: uuid.UUID, ctx: BusinessAdmin, session: SessionDep) -> None:
    try:
        await service.delete_customer(session, ctx, customer_id)
    except service.CustomerNotFoundError:
        raise _NOT_FOUND from None
    except service.CustomerHasDocumentsError:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This customer has quotes or invoices, which must be kept for 5 years (SARS). "
            "Their details can be edited but not deleted.",
        ) from None


@router.get("/{customer_id}/export")
async def export_customer(
    customer_id: uuid.UUID, ctx: BusinessAdmin, session: SessionDep
) -> dict[str, Any]:
    try:
        return await service.export_customer(session, ctx, customer_id)
    except service.CustomerNotFoundError:
        raise _NOT_FOUND from None
