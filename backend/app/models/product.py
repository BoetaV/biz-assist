import uuid
from decimal import Decimal

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class Product(TimestampMixin, Base):
    __tablename__ = "products"
    __table_args__ = (Index("ix_products_business_id_name", "business_id", "name"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    unit: Mapped[str] = mapped_column(String(20), default="each")
    # Excl. VAT. VAT is added on documents only if the business is VAT registered.
    unit_price: Mapped[Decimal]
    vat_applicable: Mapped[bool] = mapped_column(default=True)
    # Archived products stay on old documents but are hidden from pickers.
    active: Mapped[bool] = mapped_column(default=True)
