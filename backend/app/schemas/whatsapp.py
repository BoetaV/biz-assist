import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.models import WaDirection, WaKind, WaStatus


class TemplateOut(BaseModel):
    name: str
    category: str
    body: str
    header_document: bool
    button: str | None


class WhatsAppStatusOut(BaseModel):
    enabled: bool  # the server is connected to the WhatsApp Business API
    # ...and this business's plan includes sending through it (else: click-to-chat links)
    can_send: bool
    display_number: str | None
    templates: list[TemplateOut]
    unread: int


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    customer_id: uuid.UUID | None
    direction: WaDirection
    kind: WaKind
    status: WaStatus
    body: str
    template_name: str | None
    doc_type: str | None
    doc_id: uuid.UUID | None
    doc_label: str | None
    media_type: str | None
    media_filename: str | None
    error: str | None
    created_at: datetime
    sent_at: datetime | None
    delivered_at: datetime | None
    read_at: datetime | None


class ConversationOut(BaseModel):
    customer_id: uuid.UUID
    name: str
    phone: str | None
    opt_in: bool
    last: MessageOut
    unread: int
    window_open_until: datetime | None


class ThreadOut(BaseModel):
    customer_id: uuid.UUID
    name: str
    phone: str | None
    opt_in: bool
    window_open_until: datetime | None
    messages: list[MessageOut]


class ReplyIn(BaseModel):
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class SendIn(BaseModel):
    """What to send. `id` is the invoice, quote, customer (statement), reminder or payment."""

    kind: Literal["invoice", "quote", "statement", "reminder", "receipt"]
    id: uuid.UUID
    start: date | None = None  # statement period
    end: date | None = None


class ShareLinkOut(BaseModel):
    url: str


class PublicDocumentOut(BaseModel):
    kind: Literal["invoice", "quote", "statement"]
    business_name: str
    logo_url: str | None
    brand_color: str
    title: str
    number: str | None
    customer_name: str
    status: str
    issue_date: date | None
    due_date: date | None
    total: Decimal | None
    balance: Decimal | None
    can_pay: bool = False  # "Pay now": open invoice and the business takes online payments
    pay_provider: str | None = None
