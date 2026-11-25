import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class Recommendation(BaseModel):
    title: str
    detail: str


class MonthlyReportOut(BaseModel):
    id: uuid.UUID
    period: str
    label: str
    metrics: dict[str, Any]
    narrative: str
    recommendations: list[Recommendation]
    narrative_source: str
    model: str | None
    generated_at: datetime


class MonthlyReportItem(BaseModel):
    period: str
    label: str
    revenue: str
    collected: str
    overdue: str
    partial: bool
    narrative_source: str
    generated_at: datetime


class DashboardOut(BaseModel):
    metrics: dict[str, Any]
    has_activity: bool
    ai_enabled: bool
