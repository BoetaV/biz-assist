"""Yoco Checkout API (card and instant EFT payments, South Africa).

Docs: https://developer.yoco.com (Checkout API). Amounts are integer cents, ZAR only, minimum
R2.00. Webhooks are signed the "Standard Webhooks" way (webhook-id / -timestamp / -signature).
Every call uses the *business's own* secret key: money goes to their Yoco account.
"""

import base64
import hashlib
import hmac
import time
from decimal import Decimal
from typing import Any

import httpx

from app.core.config import get_settings

MIN_AMOUNT = Decimal("2.00")
WEBHOOK_EVENTS = ["payment.succeeded", "refund.succeeded", "refund.failed"]
TIMESTAMP_TOLERANCE = 180  # seconds; Yoco recommends up to 3 minutes


class YocoError(Exception):
    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def _client(secret_key: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=get_settings().yoco_api_base.rstrip("/") + "/api/",
        headers={"Authorization": f"Bearer {secret_key}"},
        timeout=httpx.Timeout(20, connect=10),
    )


def _raise_for(r: httpx.Response) -> None:
    if r.is_success:
        return
    try:
        body = r.json()
        detail = body.get("description") or body.get("message") or body.get("errorMessage")
    except ValueError:
        detail = None
    if r.status_code in (401, 403):
        raise YocoError("Yoco didn't accept that secret key.", status=r.status_code)
    raise YocoError(f"Yoco error: {detail or r.text[:200]}", status=r.status_code)


async def _call(secret_key: str, method: str, path: str, **kw: Any) -> dict[str, Any]:
    try:
        async with _client(secret_key) as client:
            r = await client.request(method, path, **kw)
    except httpx.TransportError as exc:
        raise YocoError("Couldn't reach Yoco. Try again in a moment.") from exc
    _raise_for(r)
    data: dict[str, Any] = r.json() if r.content else {}
    return data


def to_cents(amount: Decimal) -> int:
    return int((amount * 100).to_integral_value())


async def create_checkout(
    secret_key: str,
    *,
    amount: Decimal,
    success_url: str,
    cancel_url: str,
    failure_url: str,
    metadata: dict[str, str],
    idempotency_key: str,
) -> dict[str, Any]:
    """Returns the checkout: id, redirectUrl, processingMode (live | test), status..."""
    if amount < MIN_AMOUNT:
        raise YocoError("Yoco can't take payments under R2,00.")
    return await _call(
        secret_key,
        "POST",
        "checkouts",
        json={
            "amount": to_cents(amount),
            "currency": "ZAR",
            "successUrl": success_url,
            "cancelUrl": cancel_url,
            "failureUrl": failure_url,
            "metadata": metadata,
        },
        headers={"Idempotency-Key": idempotency_key},
    )


async def refund_checkout(
    secret_key: str,
    checkout_id: str,
    *,
    amount: Decimal,
    metadata: dict[str, str],
    idempotency_key: str,
) -> dict[str, Any]:
    """Returns id, refundId, message and status ("succeeded" or "pending")."""
    return await _call(
        secret_key,
        "POST",
        f"checkouts/{checkout_id}/refund",
        json={"amount": to_cents(amount), "metadata": metadata},
        headers={"Idempotency-Key": idempotency_key},
    )


async def register_webhook(secret_key: str, *, name: str, url: str) -> dict[str, Any]:
    """Returns id, mode (live | test) and secret ("whsec_...", only ever returned here)."""
    return await _call(
        secret_key,
        "POST",
        "webhooks",
        json={"name": name, "url": url, "events": WEBHOOK_EVENTS},
    )


async def delete_webhook(secret_key: str, webhook_id: str) -> None:
    await _call(secret_key, "DELETE", f"webhooks/{webhook_id}")


def verify_signature(
    raw_body: bytes,
    headers: dict[str, str],
    secret: str,
    *,
    now: float | None = None,
) -> bool:
    """Standard Webhooks: HMAC-SHA256 over "<id>.<timestamp>.<raw body>" with the base64 key
    after "whsec_", base64 encoded; the header may hold several "v1,<sig>" entries."""
    msg_id = headers.get("webhook-id")
    timestamp = headers.get("webhook-timestamp")
    signatures = headers.get("webhook-signature")
    if not (msg_id and timestamp and signatures and secret.startswith("whsec_")):
        return False
    try:
        if abs((now or time.time()) - int(timestamp)) > TIMESTAMP_TOLERANCE:
            return False  # stale or from the future: possible replay
        key = base64.b64decode(secret.removeprefix("whsec_"))
    except ValueError:
        return False
    signed = f"{msg_id}.{timestamp}.".encode() + raw_body
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
    for entry in signatures.split():
        version, _, sig = entry.partition(",")
        if version == "v1" and hmac.compare_digest(sig, expected):
            return True
    return False
