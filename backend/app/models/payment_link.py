"""Online payments (milestone 8): each business's Yoco / PayFast account, and payment links."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import Enum, ForeignKey, Index, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


def _enum(cls: type[StrEnum]) -> Enum:
    return Enum(cls, native_enum=False, length=20, validate_strings=True)


class PaymentProvider(StrEnum):
    yoco = "yoco"
    payfast = "payfast"


class PaymentLinkStatus(StrEnum):
    open = "open"  # can be paid
    paid = "paid"
    superseded = "superseded"  # the balance changed, a new link replaced it
    attention = "attention"  # paid, but something needs the owner (overpaid, invoice was void)


class PaymentAccount(TimestampMixin, Base):
    """A business's own merchant account: payments go straight to the business, never to us."""

    __tablename__ = "payment_accounts"
    __table_args__ = (
        UniqueConstraint("business_id", "provider", name="uq_payment_accounts_business_provider"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[PaymentProvider] = mapped_column(_enum(PaymentProvider))
    # Fernet-encrypted JSON (core/crypto.py): API keys, webhook secret, passphrase.
    credentials: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(10))  # live | test
    label: Mapped[str] = mapped_column(String(100))  # safe to show, e.g. "Merchant 10000100"
    webhook_id: Mapped[str | None] = mapped_column(String(100))  # Yoco subscription id


class PaymentLink(TimestampMixin, Base):
    __tablename__ = "payment_links"
    __table_args__ = (
        Index("ix_payment_links_invoice", "invoice_id", "status"),
        UniqueConstraint("provider", "provider_ref", name="uq_payment_links_provider_ref"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Set in Python (microseconds) so "latest link first" is reliable.
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC), server_default=func.now()
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"))
    provider: Mapped[PaymentProvider] = mapped_column(_enum(PaymentProvider))
    amount: Mapped[Decimal]
    status: Mapped[PaymentLinkStatus] = mapped_column(
        _enum(PaymentLinkStatus), default=PaymentLinkStatus.open
    )
    mode: Mapped[str] = mapped_column(String(10))  # live | test
    # Yoco checkout id; for PayFast our own id (m_payment_id).
    provider_ref: Mapped[str] = mapped_column(String(100))
    url: Mapped[str | None] = mapped_column(String(1024))  # Yoco hosted checkout page
    payment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("payments.id", ondelete="SET NULL")
    )
    amount_received: Mapped[Decimal | None]
    note: Mapped[str | None] = mapped_column(String(300))  # why it needs attention
    paid_at: Mapped[datetime | None]
