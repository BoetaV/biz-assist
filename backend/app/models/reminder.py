"""Payment reminders: per-business rules, and the reminders they produce for each invoice."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import Enum, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


def _enum(cls: type[StrEnum]) -> Enum:
    return Enum(cls, native_enum=False, length=20, validate_strings=True)


class ReminderChannel(StrEnum):
    whatsapp = "whatsapp"
    email = "email"


class ReminderTone(StrEnum):
    friendly = "friendly"  # before / just after the due date
    firm = "firm"  # a week or two late
    final = "final"  # a month late


class ReminderStatus(StrEnum):
    due = "due"  # ready for the owner to send (WhatsApp API sending arrives in milestone 7)
    sent = "sent"
    skipped = "skipped"


class ReminderRule(TimestampMixin, Base):
    __tablename__ = "reminder_rules"
    __table_args__ = (
        UniqueConstraint("business_id", "days_offset", name="uq_reminder_rules_business_id_days"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True
    )
    # Days relative to the due date: -3 = three days before, 0 = on the day, 7 = a week late.
    days_offset: Mapped[int]
    channel: Mapped[ReminderChannel] = mapped_column(
        _enum(ReminderChannel), default=ReminderChannel.whatsapp
    )
    tone: Mapped[ReminderTone] = mapped_column(_enum(ReminderTone), default=ReminderTone.friendly)
    active: Mapped[bool] = mapped_column(default=True)


class Reminder(TimestampMixin, Base):
    __tablename__ = "reminders"
    __table_args__ = (
        # A rule fires at most once per invoice, however often the job runs.
        UniqueConstraint("invoice_id", "rule_id", name="uq_reminders_invoice_id_rule_id"),
        Index("ix_reminders_business_id_status", "business_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customers.id", ondelete="CASCADE"), index=True
    )
    # Null for reminders the owner triggers by hand.
    rule_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("reminder_rules.id", ondelete="SET NULL")
    )
    channel: Mapped[ReminderChannel] = mapped_column(_enum(ReminderChannel))
    tone: Mapped[ReminderTone] = mapped_column(_enum(ReminderTone))
    status: Mapped[ReminderStatus] = mapped_column(
        _enum(ReminderStatus), default=ReminderStatus.due
    )
    message: Mapped[str] = mapped_column(Text)
    skip_reason: Mapped[str | None] = mapped_column(String(200))
    sent_at: Mapped[datetime | None]
