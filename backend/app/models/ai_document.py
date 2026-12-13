"""AI Writer documents: drafts the owner reviews and edits, and saved templates."""

import uuid
from enum import StrEnum
from typing import Any

from sqlalchemy import Enum, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, JSONType, TimestampMixin


class AiDocumentKind(StrEnum):
    proposal = "proposal"
    cover_letter = "cover_letter"
    payment_reminder = "payment_reminder"
    follow_up = "follow_up"
    quotation_response = "quotation_response"
    price_increase = "price_increase"
    letter = "letter"


class AiDocumentStatus(StrEnum):
    draft = "draft"
    final = "final"
    template = "template"  # reusable starting point / style example


class AiDocument(TimestampMixin, Base):
    __tablename__ = "ai_documents"
    __table_args__ = (Index("ix_ai_documents_business_id_status", "business_id", "status"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("customers.id", ondelete="SET NULL"), index=True
    )
    kind: Mapped[AiDocumentKind] = mapped_column(
        Enum(AiDocumentKind, native_enum=False, length=30, validate_strings=True)
    )
    status: Mapped[AiDocumentStatus] = mapped_column(
        Enum(AiDocumentStatus, native_enum=False, length=20, validate_strings=True),
        default=AiDocumentStatus.draft,
    )
    title: Mapped[str] = mapped_column(String(200))
    # What the owner asked for (brief, tone, language, linked quote/invoice), for regeneration.
    prompt_inputs: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    content_md: Mapped[str] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(60))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
