import re
import uuid
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, model_validator

from app.models.business import MembershipRole

HexColor = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]
DocPrefix = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2,6}$")]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]

# SA VAT numbers are 10 digits starting with 4.
_SA_VAT_RE = re.compile(r"^4\d{9}$")


def _check_vat(vat_registered: bool | None, vat_no: str | None) -> None:
    if vat_registered and not vat_no:
        raise ValueError("A VAT number is required when the business is VAT registered")
    if vat_no and not _SA_VAT_RE.match(vat_no):
        raise ValueError("VAT number must be 10 digits starting with 4")


class BankDetails(BaseModel):
    bank_name: ShortText
    account_holder: ShortText
    account_number: Annotated[str, StringConstraints(pattern=r"^\d{6,16}$")]
    branch_code: Annotated[str, StringConstraints(pattern=r"^\d{6}$")]
    account_type: ShortText = "Current"


class BusinessCreate(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    trading_name: ShortText | None = None
    reg_no: Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)] | None = None
    vat_registered: bool = False
    vat_no: Annotated[str, StringConstraints(strip_whitespace=True)] | None = None
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
    email: EmailStr | None = None
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)] | None = None
    bank_details: BankDetails | None = None
    brand_color: HexColor = "#3B6EF6"
    invoice_prefix: DocPrefix = "INV"
    quote_prefix: DocPrefix = "QUO"
    credit_note_prefix: DocPrefix = "CN"
    payment_terms_days: int = Field(default=30, ge=0, le=365)

    @model_validator(mode="after")
    def _vat(self) -> Self:
        if self.vat_no == "":
            self.vat_no = None
        _check_vat(self.vat_registered, self.vat_no)
        return self


class BusinessUpdate(BaseModel):
    """Partial update. VAT consistency is checked against the merged record in the service."""

    name: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
        | None
    ) = None
    trading_name: ShortText | None = None
    reg_no: Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)] | None = None
    vat_registered: bool | None = None
    vat_no: Annotated[str, StringConstraints(strip_whitespace=True)] | None = None
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
    email: EmailStr | None = None
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)] | None = None
    bank_details: BankDetails | None = None
    brand_color: HexColor | None = None
    invoice_prefix: DocPrefix | None = None
    quote_prefix: DocPrefix | None = None
    credit_note_prefix: DocPrefix | None = None
    payment_terms_days: int | None = Field(default=None, ge=0, le=365)
    wa_auto_reminders: bool | None = None
    wa_monthly_report: bool | None = None


class BusinessOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    trading_name: str | None
    reg_no: str | None
    vat_registered: bool
    vat_no: str | None
    address: str | None
    email: str | None
    phone: str | None
    logo_url: str | None
    bank_details: BankDetails | None
    brand_color: str
    invoice_prefix: str
    quote_prefix: str
    credit_note_prefix: str
    payment_terms_days: int
    currency: str
    wa_auto_reminders: bool
    wa_monthly_report: bool
    role: MembershipRole | None = None


class BusinessSummary(BaseModel):
    id: uuid.UUID
    name: str
    logo_url: str | None
    role: MembershipRole


def check_vat_consistency(vat_registered: bool, vat_no: str | None) -> None:
    _check_vat(vat_registered, vat_no)
