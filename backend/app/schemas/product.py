import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator

from app.schemas.common import NonNegativeMoney

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Unit = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class ProductCreate(BaseModel):
    name: Name
    description: Description | None = None
    unit: Unit = "each"
    unit_price: NonNegativeMoney
    vat_applicable: bool = True
    active: bool = True

    @field_validator("description", mode="before")
    @classmethod
    def _blank(cls, v: object) -> object:
        return None if isinstance(v, str) and not v.strip() else v

    @field_validator("unit", mode="before")
    @classmethod
    def _unit_default(cls, v: object) -> object:
        return "each" if v is None or (isinstance(v, str) and not v.strip()) else v


class ProductUpdate(BaseModel):
    name: Name | None = None
    description: Description | None = None
    unit: Unit | None = None
    unit_price: NonNegativeMoney | None = None
    vat_applicable: bool | None = None
    active: bool | None = None


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    unit: str
    unit_price: NonNegativeMoney
    vat_applicable: bool
    active: bool
    created_at: datetime
    updated_at: datetime
