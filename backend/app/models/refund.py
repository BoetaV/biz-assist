"""Money that went back to the customer, or was taken back by a bank (milestone 16)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import CheckConstraint, Enum, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


def _enum(cls: type[StrEnum]) -> Enum:
    return Enum(cls, native_enum=False, length=20, validate_strings=True)


class RefundKind(StrEnum):
    refund = "refund"  # the business chose to give it back
    chargeback = "chargeback"  # the customer disputed a card payment with their bank
    bank_reversal = "bank_reversal"  # an EFT or debit order bounced or was reversed


class RefundStatus(StrEnum):
    pending = "pending"  # asked the provider; nothing has changed on the invoice yet
    succeeded = "succeeded"
    failed = "failed"


class RefundOutcome(StrEnum):
    credit = "credit"  # the customer no longer owes it: a credit note goes with the refund
    reopen = "reopen"  # the customer still owes it: the invoice is open again


class Refund(TimestampMixin, Base):
    __tablename__ = "refunds"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        Index("ix_refunds_business_id_status", "business_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    payment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("payments.id", ondelete="CASCADE"), index=True
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"), index=True
    )
    kind: Mapped[RefundKind] = mapped_column(_enum(RefundKind))
    outcome: Mapped[RefundOutcome] = mapped_column(_enum(RefundOutcome))
    status: Mapped[RefundStatus] = mapped_column(_enum(RefundStatus))
    amount: Mapped[Decimal]
    reason: Mapped[str] = mapped_column(String(400))
    # Refunding goods that never arrived: also settles the short delivery.
    for_shortfall: Mapped[bool] = mapped_column(default=False)
    provider: Mapped[str | None] = mapped_column(String(20))  # yoco when we asked them to do it
    provider_refund_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    failure_reason: Mapped[str | None] = mapped_column(String(300))
    effective_on: Mapped[date | None]  # when the money moved; set once it succeeded
    credit_note_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("credit_notes.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    settled_at: Mapped[datetime | None]
