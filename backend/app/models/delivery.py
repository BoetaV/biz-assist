"""Delivery notes and proof of delivery (milestone 13)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    Enum,
    ForeignKey,
    Index,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.customer import Customer
from app.models.document import Invoice


class DeliveryStatus(StrEnum):
    issued = "issued"
    out_for_delivery = "out_for_delivery"
    delivered = "delivered"
    partially_delivered = "partially_delivered"
    disputed = "disputed"  # the customer reported a problem
    cancelled = "cancelled"


class DeliveryNote(TimestampMixin, Base):
    __tablename__ = "delivery_notes"
    __table_args__ = (
        UniqueConstraint("business_id", "number", name="uq_delivery_notes_number"),
        Index("ix_delivery_notes_business_id_status", "business_id", "status"),
        Index("ix_delivery_notes_invoice_id", "invoice_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"))
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id", ondelete="RESTRICT"))
    number: Mapped[str] = mapped_column(String(30))
    status: Mapped[DeliveryStatus] = mapped_column(
        Enum(DeliveryStatus, native_enum=False, length=20, validate_strings=True),
        default=DeliveryStatus.issued,
    )
    issue_date: Mapped[date]
    deliver_to: Mapped[str | None] = mapped_column(Text)
    instructions: Mapped[str | None] = mapped_column(Text)
    delivered_at: Mapped[datetime | None]
    gps_lat: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    gps_lng: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    signed_by_name: Mapped[str | None] = mapped_column(String(200))
    # How the delivery was recorded: screen (signed on a phone), photo, or office.
    captured_by: Mapped[str | None] = mapped_column(String(20))
    # A photo of a paper note arrived and nobody has checked it for hand-changed quantities.
    needs_check: Mapped[bool] = mapped_column(default=False)
    customer_confirmed_at: Mapped[datetime | None]
    exception_reason: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )

    customer: Mapped[Customer] = relationship(lazy="raise")
    invoice: Mapped[Invoice] = relationship(lazy="raise")
    lines: Mapped[list[DeliveryNoteLine]] = relationship(
        order_by="DeliveryNoteLine.position", cascade="all, delete-orphan", lazy="raise"
    )


class DeliveryNoteLine(Base):
    __tablename__ = "delivery_note_lines"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    delivery_note_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("delivery_notes.id", ondelete="CASCADE"), index=True
    )
    document_line_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_lines.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int]
    description: Mapped[str] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(String(20))
    qty_ordered: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    qty_delivered: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    # Short-delivered quantity settled with a credit note (milestone 14).
    qty_credited: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("0"))


class DeliveryFile(Base):
    """Signatures and photos. Kept in the database, not public storage: they're evidence and
    personal information, so they're only ever served through a tenant-scoped endpoint."""

    __tablename__ = "delivery_files"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    delivery_note_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("delivery_notes.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(20))  # signature | photo
    source: Mapped[str] = mapped_column(String(20))  # screen | whatsapp | office
    mime: Mapped[str] = mapped_column(String(50))
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    sha256: Mapped[str] = mapped_column(String(64))
    # The WhatsApp message it came from: Meta retries webhooks, each photo is stored once.
    wa_message_id: Mapped[str | None] = mapped_column(String(128), unique=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
