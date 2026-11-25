import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.models import PaymentLinkStatus, PaymentProvider

Secret = Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=200)]


class PaymentAccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    provider: PaymentProvider
    mode: str
    label: str
    created_at: datetime


class PaymentSettingsOut(BaseModel):
    accounts: list[PaymentAccountOut]
    preferred: PaymentProvider | None
    yoco_webhook_url: str
    payfast_notify_url: str


class YocoConnectIn(BaseModel):
    secret_key: Secret


class PayFastConnectIn(BaseModel):
    merchant_id: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{5,12}$")]
    merchant_key: Annotated[
        str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9]{6,40}$")
    ]
    passphrase: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = (
        None
    )
    sandbox: bool = False


class PreferredIn(BaseModel):
    provider: PaymentProvider


class PaymentLinkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_id: uuid.UUID
    provider: PaymentProvider
    amount: Decimal
    status: PaymentLinkStatus
    mode: str
    amount_received: Decimal | None
    note: str | None
    paid_at: datetime | None
    created_at: datetime


class PayActionOut(BaseModel):
    provider: str
    method: Literal["GET", "POST"]
    url: str
    fields: dict[str, str]
