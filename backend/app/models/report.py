"""Monthly business reports and AI token usage."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, JSONType, TimestampMixin


class MonthlyReport(TimestampMixin, Base):
    __tablename__ = "monthly_reports"
    __table_args__ = (UniqueConstraint("business_id", "period", name="uq_monthly_reports_period"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True
    )
    period: Mapped[str] = mapped_column(String(7))  # "2026-10"
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONType)
    narrative: Mapped[str] = mapped_column(Text)
    recommendations: Mapped[list[dict[str, str]]] = mapped_column(JSONType)
    # "claude" or "rules" (no API key, or the AI call failed)
    narrative_source: Mapped[str] = mapped_column(String(20))
    model: Mapped[str | None] = mapped_column(String(60))
    generated_at: Mapped[datetime] = mapped_column(server_default=func.now())
    # PDFs are rendered on demand from the stored metrics, so nothing is stored yet.
    pdf_url: Mapped[str | None] = mapped_column(String(1024))


class AiUsage(Base):
    """Token usage per business and feature (CLAUDE.md §6: log token usage per business)."""

    __tablename__ = "ai_usage"
    __table_args__ = (Index("ix_ai_usage_business_id_created_at", "business_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    feature: Mapped[str] = mapped_column(String(50))
    model: Mapped[str] = mapped_column(String(60))
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    request_id: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
