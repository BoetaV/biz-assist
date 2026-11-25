import re
import uuid
from datetime import datetime
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
)

from app.schemas.common import NonNegativeMoney
from app.services.parsing import normalize_phone

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
OptText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]

_SA_VAT_RE = re.compile(r"^4\d{9}$")
MAX_TAGS = 20


def _blank_to_none(v: object) -> object:
    return None if isinstance(v, str) and not v.strip() else v


def _clean_tags(tags: list[str]) -> list[str]:
    seen: dict[str, str] = {}
    for t in tags:
        t = " ".join(t.split())[:40]
        if t and t.lower() not in seen:
            seen[t.lower()] = t
    if len(seen) > MAX_TAGS:
        raise ValueError(f"At most {MAX_TAGS} tags")
    return list(seen.values())


class _CustomerFields(BaseModel):
    @field_validator(
        "contact_person",
        "email",
        "phone_whatsapp",
        "address",
        "vat_no",
        "notes",
        "credit_limit",
        mode="before",
        check_fields=False,
    )
    @classmethod
    def _blank(cls, v: object) -> object:
        return _blank_to_none(v)

    @field_validator("phone_whatsapp", check_fields=False)
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        return normalize_phone(v) if v else None

    @field_validator("vat_no", check_fields=False)
    @classmethod
    def _vat(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.replace(" ", "")
        if not _SA_VAT_RE.match(v):
            raise ValueError("VAT number must be 10 digits starting with 4")
        return v

    @field_validator("email", check_fields=False)
    @classmethod
    def _lower(cls, v: str | None) -> str | None:
        return v.lower() if v else None

    @field_validator("tags", check_fields=False)
    @classmethod
    def _tags(cls, v: list[str] | None) -> list[str] | None:
        return _clean_tags(v) if v is not None else None


class CustomerCreate(_CustomerFields):
    name: Name
    contact_person: OptText | None = None
    email: EmailStr | None = None
    phone_whatsapp: str | None = None
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
    vat_no: str | None = None
    tags: list[str] = Field(default_factory=list)
    notes: LongText | None = None
    credit_limit: NonNegativeMoney | None = None
    whatsapp_opt_in: bool = False


class CustomerUpdate(_CustomerFields):
    name: Name | None = None
    contact_person: OptText | None = None
    email: EmailStr | None = None
    phone_whatsapp: str | None = None
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
    vat_no: str | None = None
    tags: list[str] | None = None
    notes: LongText | None = None
    credit_limit: NonNegativeMoney | None = None
    whatsapp_opt_in: bool | None = None


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    contact_person: str | None
    email: str | None
    phone_whatsapp: str | None
    address: str | None
    vat_no: str | None
    tags: list[str]
    notes: str | None
    credit_limit: NonNegativeMoney | None
    whatsapp_opt_in: bool
    whatsapp_opt_in_at: datetime | None
    whatsapp_opted_out_at: datetime | None
    created_at: datetime
    updated_at: datetime
