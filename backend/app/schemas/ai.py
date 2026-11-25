import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models import AiDocumentKind, AiDocumentStatus

Tone = Literal["friendly", "professional", "formal", "firm"]
Language = Literal["en", "af", "zu", "xh"]
Length = Literal["short", "standard", "detailed"]
Channel = Literal["whatsapp", "email"]


class GenerateIn(BaseModel):
    kind: AiDocumentKind
    customer_id: uuid.UUID | None = None
    quote_id: uuid.UUID | None = None
    invoice_id: uuid.UUID | None = None
    template_id: uuid.UUID | None = None
    brief: Annotated[str, StringConstraints(strip_whitespace=True, max_length=6000)] = ""
    tone: Tone = "professional"
    language: Language = "en"
    length: Length = "standard"
    channel: Channel = "whatsapp"  # payment reminders only
    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None


class AiDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: AiDocumentKind
    status: AiDocumentStatus
    title: str
    customer_id: uuid.UUID | None
    customer_name: str | None = None
    prompt_inputs: dict[str, object]
    content_md: str
    model: str | None
    created_at: datetime
    updated_at: datetime


class AiDocumentListItem(BaseModel):
    id: uuid.UUID
    kind: AiDocumentKind
    status: AiDocumentStatus
    title: str
    customer_name: str | None
    updated_at: datetime


class AiDocumentUpdate(BaseModel):
    title: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
        | None
    ) = None
    content_md: Annotated[str, StringConstraints(max_length=60000)] | None = None
    status: Literal["draft", "final"] | None = None
    customer_id: uuid.UUID | None = None


class RenderIn(BaseModel):
    """Preview unsaved edits exactly as the PDF will look."""

    title: Annotated[str, StringConstraints(max_length=200)] = ""
    content_md: Annotated[str, StringConstraints(max_length=60000)]
    customer_id: uuid.UUID | None = None


class QuoteFromTextIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=4000)]


class SuggestedLine(BaseModel):
    product_id: uuid.UUID | None
    description: str
    qty: Decimal
    unit: str | None
    unit_price: Decimal | None  # only from the business's own product prices
    vat_applicable: bool


class QuoteFromTextOut(BaseModel):
    lines: list[SuggestedLine] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


class AiStatusOut(BaseModel):
    enabled: bool
    model: str
    fast_model: str
