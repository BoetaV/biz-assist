import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
    model_validator,
)

from app.models import InvoiceStatus, PaymentMethod, QuoteStatus
from app.schemas.common import Money, NonNegativeMoney
from app.services.parsing import parse_money

Qty = Annotated[
    Decimal,
    BeforeValidator(lambda v: v.replace(",", ".").replace(" ", "") if isinstance(v, str) else v),
    Field(gt=0, max_digits=12, decimal_places=3),
    # "2.500" -> "2.5", "3.000" -> "3"
    PlainSerializer(lambda d: f"{d.normalize():f}", return_type=str, when_used="json"),
]
Percent = Annotated[
    Decimal,
    BeforeValidator(lambda v: v.replace(",", ".").strip() if isinstance(v, str) else v),
    Field(ge=0, le=100, max_digits=5, decimal_places=2),
    PlainSerializer(lambda d: f"{d.normalize():f}", return_type=str, when_used="json"),
]
OptText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]

MAX_LINES = 200

EffectiveQuoteStatus = Literal["draft", "sent", "accepted", "declined", "expired", "converted"]
EffectiveInvoiceStatus = Literal[
    "draft", "sent", "partially_paid", "paid", "overdue", "credited", "void"
]


class LineIn(BaseModel):
    product_id: uuid.UUID | None = None
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    unit: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)] | None = None
    qty: Qty = Decimal(1)
    unit_price: NonNegativeMoney
    discount_pct: Percent = Decimal(0)
    vat_applicable: bool = True


class _DocumentIn(BaseModel):
    customer_id: uuid.UUID
    issue_date: date | None = None  # default: today (Johannesburg)
    lines: list[LineIn] = Field(default_factory=list, max_length=MAX_LINES)
    notes: OptText | None = None
    terms: OptText | None = None


class QuoteIn(_DocumentIn):
    valid_until: date | None = None  # default: issue date + 30 days

    @model_validator(mode="after")
    def _dates(self) -> Self:
        if self.issue_date and self.valid_until and self.valid_until < self.issue_date:
            raise ValueError("Valid-until date can't be before the quote date")
        return self


class InvoiceIn(_DocumentIn):
    due_date: date | None = None  # default: issue date + business payment terms

    @model_validator(mode="after")
    def _dates(self) -> Self:
        if self.issue_date and self.due_date and self.due_date < self.issue_date:
            raise ValueError("Due date can't be before the invoice date")
        return self


class CustomerRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    contact_person: str | None
    email: str | None
    phone_whatsapp: str | None
    address: str | None
    vat_no: str | None
    whatsapp_opt_in: bool


class LineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    position: int
    product_id: uuid.UUID | None
    description: str
    unit: str | None
    qty: Qty
    unit_price: Money
    discount_pct: Percent
    vat_rate: Percent
    line_total: Money


class VatLine(BaseModel):
    rate: Percent
    net: Money
    vat: Money


class _DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    number: str | None
    customer: CustomerRef
    issue_date: date
    subtotal: Money
    vat_total: Money
    total: Money
    notes: str | None
    terms: str | None
    sent_at: datetime | None
    created_at: datetime
    updated_at: datetime
    lines: list[LineOut]
    vat_breakdown: list[VatLine]


class QuoteOut(_DocumentOut):
    status: EffectiveQuoteStatus
    valid_until: date
    accepted_at: datetime | None
    declined_at: datetime | None
    converted_invoice_id: uuid.UUID | None


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_id: uuid.UUID
    amount: Money
    method: PaymentMethod
    reference: str | None
    paid_at: date
    created_at: datetime
    provider: str | None = None  # "yoco" | "payfast" for payments made online


class CreditNoteRef(BaseModel):
    id: uuid.UUID
    number: str
    issue_date: date
    total: Money
    reason: str


class InvoiceOut(_DocumentOut):
    status: EffectiveInvoiceStatus
    due_date: date
    days_overdue: int
    amount_paid: Money
    amount_credited: Money
    balance: Money
    source_quote_id: uuid.UUID | None
    voided_at: datetime | None
    void_reason: str | None
    payments: list[PaymentOut]
    credit_notes: list[CreditNoteRef]


class QuoteListItem(BaseModel):
    id: uuid.UUID
    number: str | None
    status: EffectiveQuoteStatus
    customer_id: uuid.UUID
    customer_name: str
    issue_date: date
    valid_until: date
    total: Money


class InvoiceListItem(BaseModel):
    id: uuid.UUID
    number: str | None
    status: EffectiveInvoiceStatus
    customer_id: uuid.UUID
    customer_name: str
    issue_date: date
    due_date: date
    days_overdue: int
    total: Money
    balance: Money


class InvoiceSummary(BaseModel):
    outstanding: Money
    overdue: Money
    unpaid_count: int
    overdue_count: int
    draft_count: int
    paid_last_30_days: Money


class PaymentIn(BaseModel):
    amount: Annotated[
        Decimal,
        BeforeValidator(lambda v: parse_money(v) if isinstance(v, str | int | float) else v),
        Field(gt=0, max_digits=14, decimal_places=2),
    ]
    method: PaymentMethod = PaymentMethod.eft
    reference: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = (
        None
    )
    paid_at: date | None = None  # default: today


class VoidIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


QuoteStatusFilter = Literal["draft", "sent", "accepted", "declined", "expired", "converted", "open"]
InvoiceStatusFilter = Literal[
    "draft", "unpaid", "overdue", "partially_paid", "paid", "credited", "void"
]

__all__ = ["InvoiceStatus", "QuoteStatus"]


class CreditNoteIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
    lines: list[LineIn] = Field(min_length=1, max_length=MAX_LINES)


class CreditNoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    number: str
    invoice_id: uuid.UUID
    invoice_number: str
    customer: CustomerRef
    issue_date: date
    reason: str
    subtotal: Money
    vat_total: Money
    total: Money
    lines: list[LineOut]
    vat_breakdown: list[VatLine]
    created_at: datetime


class CreditNoteListItem(BaseModel):
    id: uuid.UUID
    number: str
    invoice_id: uuid.UUID
    invoice_number: str
    customer_id: uuid.UUID
    customer_name: str
    issue_date: date
    reason: str
    total: Money
