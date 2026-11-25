"""WhatsApp messages, both directions, one row per message (CLAUDE.md §8)."""

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import Enum, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, JSONType, TimestampMixin


def _enum(cls: type[StrEnum]) -> Enum:
    return Enum(cls, native_enum=False, length=20, validate_strings=True)


class WaDirection(StrEnum):
    inbound = "inbound"
    outbound = "outbound"


class WaKind(StrEnum):
    text = "text"  # free text: only inside the 24-hour customer-service window
    document = "document"  # a PDF with a caption: also only inside the window
    template = "template"  # an approved template: the only way to start a conversation
    media = "media"  # inbound photo, voice note, file...


class WaStatus(StrEnum):
    queued = "queued"  # waiting for the worker
    sent = "sent"  # accepted by WhatsApp
    delivered = "delivered"
    read = "read"
    failed = "failed"
    received = "received"  # inbound


# Status only moves forward (webhooks can arrive out of order).
STATUS_RANK = {
    WaStatus.queued: 0,
    WaStatus.sent: 1,
    WaStatus.delivered: 2,
    WaStatus.read: 3,
    WaStatus.failed: 4,
    WaStatus.received: 0,
}


class WhatsAppMessage(TimestampMixin, Base):
    __tablename__ = "whatsapp_messages"
    __table_args__ = (
        Index("ix_whatsapp_messages_business_customer", "business_id", "customer_id", "created_at"),
        Index("ix_whatsapp_messages_document", "business_id", "doc_type", "doc_id"),
        # Inbound routing looks up the latest message to a phone number.
        Index("ix_whatsapp_messages_phone", "phone", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Set in Python (microseconds) so a conversation keeps its order even within one second.
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC), server_default=func.now()
    )
    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    # Null for messages to the owner (monthly report). Deleted with the customer (POPIA).
    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE")
    )
    direction: Mapped[WaDirection] = mapped_column(_enum(WaDirection))
    kind: Mapped[WaKind] = mapped_column(_enum(WaKind))
    status: Mapped[WaStatus] = mapped_column(_enum(WaStatus))
    phone: Mapped[str] = mapped_column(String(20))  # the other party, E.164
    body: Mapped[str] = mapped_column(Text, default="")  # what the conversation view shows
    template_name: Mapped[str | None] = mapped_column(String(60))
    # Template body parameters, the share-link token and so on: enough to (re)send.
    params: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    # The document this message carries: invoice | quote | statement | reminder | receipt | report
    doc_type: Mapped[str | None] = mapped_column(String(20))
    doc_id: Mapped[uuid.UUID | None]
    doc_label: Mapped[str | None] = mapped_column(String(60))  # e.g. "INV-000123"
    # Inbound media (photo of a proof of payment, a voice note...): fetched on demand.
    media_id: Mapped[str | None] = mapped_column(String(128))
    media_type: Mapped[str | None] = mapped_column(String(20))
    media_mime: Mapped[str | None] = mapped_column(String(100))
    media_filename: Mapped[str | None] = mapped_column(String(200))
    wa_message_id: Mapped[str | None] = mapped_column(String(128), unique=True)
    error: Mapped[str | None] = mapped_column(String(500))
    sent_at: Mapped[datetime | None]
    delivered_at: Mapped[datetime | None]
    read_at: Mapped[datetime | None]
    seen_at: Mapped[datetime | None]  # inbound: when the owner opened the conversation
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
