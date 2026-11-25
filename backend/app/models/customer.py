import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, JSONType, TimestampMixin


class Customer(TimestampMixin, Base):
    __tablename__ = "customers"
    __table_args__ = (Index("ix_customers_business_id_name", "business_id", "name"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    contact_person: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320))
    # E.164, e.g. +27821234567. Normalised on the way in so WhatsApp sends just work.
    phone_whatsapp: Mapped[str | None] = mapped_column(String(20))
    address: Mapped[str | None] = mapped_column(Text)
    vat_no: Mapped[str | None] = mapped_column(String(20))
    tags: Mapped[list[str]] = mapped_column(JSONType, default=list)
    notes: Mapped[str | None] = mapped_column(Text)
    credit_limit: Mapped[Decimal | None]

    # POPIA: no WhatsApp marketing without recorded opt-in.
    whatsapp_opt_in: Mapped[bool] = mapped_column(default=False)
    whatsapp_opt_in_at: Mapped[datetime | None]
    # Set when the customer replied STOP (cleared by START, or by the owner recording renewed
    # agreement). While set, nothing at all is sent to them, not even inside the 24-hour window.
    whatsapp_opted_out_at: Mapped[datetime | None]
