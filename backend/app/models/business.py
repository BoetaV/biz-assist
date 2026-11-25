from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import Enum, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.user import User


class Business(TimestampMixin, Base):
    __tablename__ = "businesses"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    trading_name: Mapped[str | None] = mapped_column(String(200))
    reg_no: Mapped[str | None] = mapped_column(String(50))
    vat_no: Mapped[str | None] = mapped_column(String(20))
    vat_registered: Mapped[bool] = mapped_column(default=False)
    address: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(32))
    logo_url: Mapped[str | None] = mapped_column(String(1024))
    bank_details: Mapped[dict[str, Any] | None]
    brand_color: Mapped[str] = mapped_column(String(7), default="#3B6EF6")
    invoice_prefix: Mapped[str] = mapped_column(String(10), default="INV")
    quote_prefix: Mapped[str] = mapped_column(String(10), default="QUO")
    credit_note_prefix: Mapped[str] = mapped_column(String(10), default="CN")
    payment_terms_days: Mapped[int] = mapped_column(default=30)
    currency: Mapped[str] = mapped_column(String(3), default="ZAR")
    # WhatsApp automation (milestone 7)
    wa_auto_reminders: Mapped[bool] = mapped_column(default=False)
    wa_monthly_report: Mapped[bool] = mapped_column(default=True)
    # Online payments (milestone 8): which connected provider "Pay now" uses.
    payment_provider: Mapped[str | None] = mapped_column(String(20))
    # Subscription (milestone 9), see services/plans.py. `plan` is the plan paid for; the plan
    # in force is plans.effective_plan() (trial, grace period and lapsed payments included).
    plan: Mapped[str] = mapped_column(String(20), default="free", server_default="free")
    plan_status: Mapped[str | None] = mapped_column(String(20))  # active | cancelled
    plan_renews_at: Mapped[datetime | None]  # paid up to here
    trial_ends_at: Mapped[datetime | None]
    billing_token: Mapped[str | None] = mapped_column(String(64))  # PayFast subscription token

    memberships: Mapped[list[Membership]] = relationship(back_populates="business")


class MembershipRole(StrEnum):
    owner = "owner"
    admin = "admin"
    staff = "staff"
    accountant = "accountant"  # read-only, plus VAT summary and exports (milestone 12)


class Membership(TimestampMixin, Base):
    __tablename__ = "memberships"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[MembershipRole] = mapped_column(
        Enum(MembershipRole, native_enum=False, length=16, validate_strings=True)
    )

    user: Mapped[User] = relationship(back_populates="memberships")
    business: Mapped[Business] = relationship(back_populates="memberships")
