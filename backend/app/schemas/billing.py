from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from app.services.plans import PlanId, PlanState


class PlanOut(BaseModel):
    id: str
    name: str
    price: Decimal
    tagline: str
    documents: int | None
    ai: int | None
    whatsapp: int | None
    auto_reminders: bool
    seats: int
    bank_import: bool
    highlights: list[str]


class UsageOut(BaseModel):
    quota: Literal["documents", "ai", "whatsapp"]
    label: str
    used: int
    limit: int | None


class BillingOut(BaseModel):
    plan: PlanOut  # the plan in force now
    state: PlanState
    paid_plan: str | None
    renews_at: datetime | None
    trial_ends_at: datetime | None
    usage_resets_at: datetime
    usage: list[UsageOut]
    plans: list[PlanOut]
    billing_enabled: bool


class CheckoutIn(BaseModel):
    plan: PlanId


class CheckoutOut(BaseModel):
    """POST these fields to `action` (a browser form submit) to open PayFast."""

    action: str
    fields: dict[str, str]
