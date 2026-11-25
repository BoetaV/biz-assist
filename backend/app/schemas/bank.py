import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import Money

TxnStatus = Literal["review", "matched", "ignored"]


class ImportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    format: str
    added: int
    duplicates: int
    debits_skipped: int
    rows_skipped: int
    created_at: datetime


class SuggestionOut(BaseModel):
    invoice_id: uuid.UUID
    number: str
    customer_name: str
    balance: Money
    confidence: Literal["high", "medium"]
    reasons: list[str]


class TransactionOut(BaseModel):
    id: uuid.UUID
    posted_on: date
    description: str
    amount: Money
    status: TxnStatus
    invoice_id: uuid.UUID | None
    invoice_number: str | None
    customer_name: str | None
    suggestion: SuggestionOut | None


class TransactionsOut(BaseModel):
    items: list[TransactionOut]
    counts: dict[str, int]


class MatchIn(BaseModel):
    invoice_id: uuid.UUID


class MatchManyIn(BaseModel):
    items: list[tuple[uuid.UUID, uuid.UUID]] = Field(max_length=200)  # (transaction, invoice)


class MatchManyOut(BaseModel):
    matched: int
    failed: list[dict[str, str]]
