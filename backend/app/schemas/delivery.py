import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, PlainSerializer, StringConstraints

from app.models import DeliveryStatus
from app.schemas.common import Money
from app.services.closure import DeliveryState, OrderState


def _plain(value: Decimal) -> str:
    return f"{value.normalize():f}"


QtyOut = Annotated[Decimal, PlainSerializer(_plain, return_type=str)]
QtyIn = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=3)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]


class NoteLineOut(BaseModel):
    id: uuid.UUID
    document_line_id: uuid.UUID
    description: str
    unit: str | None
    qty_ordered: QtyOut
    qty_delivered: QtyOut | None
    qty_credited: QtyOut


class DeliveryFileOut(BaseModel):
    id: uuid.UUID
    kind: Literal["signature", "photo"]
    source: str
    created_at: datetime


class NoteListItem(BaseModel):
    id: uuid.UUID
    number: str
    status: DeliveryStatus
    needs_check: bool
    invoice_id: uuid.UUID
    invoice_number: str
    customer_id: uuid.UUID
    customer_name: str
    issue_date: date
    delivered_at: datetime | None
    customer_confirmed_at: datetime | None


class NoteOut(NoteListItem):
    customer_phone: str | None
    deliver_to: str | None
    instructions: str | None
    signed_by_name: str | None
    captured_by: str | None
    gps_lat: Decimal | None
    gps_lng: Decimal | None
    exception_reason: str | None
    lines: list[NoteLineOut]
    files: list[DeliveryFileOut]
    delivery_url: str  # what the QR code holds: send it to the driver


class CreateLine(BaseModel):
    document_line_id: uuid.UUID
    qty: QtyIn


class CreateNoteIn(BaseModel):
    lines: list[CreateLine] | None = Field(default=None, max_length=200)  # None: all that's left
    deliver_to: Text | None = None
    instructions: Text | None = None


class DeliveredLine(BaseModel):
    id: uuid.UUID  # delivery note line
    qty: QtyIn


class RecordIn(BaseModel):
    """Recorded in the office, or confirming the quantities on a photo."""

    lines: list[DeliveredLine] = Field(default_factory=list, max_length=200)
    signed_by: Name | None = None
    reason: Text | None = None


class ResolveIn(BaseModel):
    outcome: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class ShortLine(BaseModel):
    document_line_id: uuid.UUID
    description: str
    qty: QtyOut


class OrderOut(BaseModel):
    state: OrderState
    delivery: DeliveryState
    settled: bool
    notes: list[NoteListItem]
    remaining: list[ShortLine]  # can still go on a new delivery note
    shortfall: list[ShortLine]
    credit_total: Money | None  # value of the drafted credit note for the shortfall


class AttentionItem(BaseModel):
    kind: Literal["disputed", "check_photo", "short_delivery", "payment", "refund", "bank"]
    title: str
    detail: str
    href: str
    invoice_id: uuid.UUID | None
    delivery_note_id: uuid.UUID | None
    amount: Money | None
    at: datetime | date | None


# --- the public signing page (no prices, no contact details) ----------------------------


class PublicLine(BaseModel):
    id: uuid.UUID
    description: str
    unit: str | None
    qty_ordered: QtyOut
    qty_delivered: QtyOut | None


class PublicDelivery(BaseModel):
    business_name: str
    logo_url: str | None
    brand_color: str
    number: str
    customer_name: str
    deliver_to: str | None
    instructions: str | None
    can_sign: bool
    status: DeliveryStatus
    delivered_at: datetime | None
    lines: list[PublicLine]


class SignIn(BaseModel):
    signed_by: Name
    lines: list[DeliveredLine] = Field(default_factory=list, max_length=200)
    reason: Text | None = None
    lat: Annotated[Decimal, Field(ge=-90, le=90)] | None = None
    lng: Annotated[Decimal, Field(ge=-180, le=180)] | None = None
