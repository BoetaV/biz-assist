import uuid
from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, Field, field_validator

from app.models import ReminderChannel, ReminderStatus, ReminderTone
from app.schemas.common import Money


class AgeingOut(BaseModel):
    current: Money
    d30: Money
    d60: Money
    d90: Money
    d120: Money
    total: Money
    overdue: Money


class CustomerAgeingOut(BaseModel):
    customer_id: uuid.UUID
    name: str
    phone_whatsapp: str | None
    whatsapp_opt_in: bool
    email: str | None
    invoices: int
    oldest_due: date
    days_overdue: int
    ageing: AgeingOut


class AgeingReportOut(BaseModel):
    as_of: date
    totals: AgeingOut
    customers: list[CustomerAgeingOut]


class StatementLineOut(BaseModel):
    date: date
    kind: str
    reference: str
    description: str
    debit: Money
    credit: Money
    balance: Money


class StatementOut(BaseModel):
    customer_id: uuid.UUID
    start: date
    end: date
    opening_balance: Money
    closing_balance: Money
    lines: list[StatementLineOut]
    ageing: AgeingOut


class ReminderRuleIn(BaseModel):
    days_offset: Annotated[int, Field(ge=-30, le=120)]
    tone: ReminderTone = ReminderTone.friendly
    channel: ReminderChannel = ReminderChannel.whatsapp
    active: bool = True


class ReminderRulesIn(BaseModel):
    rules: Annotated[list[ReminderRuleIn], Field(max_length=10)]

    @field_validator("rules")
    @classmethod
    def _unique(cls, v: list[ReminderRuleIn]) -> list[ReminderRuleIn]:
        offsets = [r.days_offset for r in v]
        if len(offsets) != len(set(offsets)):
            raise ValueError("Two reminders can't be on the same day")
        return v


class ReminderRuleOut(BaseModel):
    id: uuid.UUID
    days_offset: int
    tone: ReminderTone
    channel: ReminderChannel
    active: bool


class ReminderOut(BaseModel):
    id: uuid.UUID
    invoice_id: uuid.UUID
    invoice_number: str
    customer_id: uuid.UUID
    customer_name: str
    phone_whatsapp: str | None
    email: str | None
    balance: Money
    days_overdue: int
    channel: ReminderChannel
    tone: ReminderTone
    status: ReminderStatus
    message: str
    skip_reason: str | None
    created_at: datetime
    sent_at: datetime | None
