"""PayFast custom integration (card, instant EFT, SnapScan, Zapper... South Africa).

The customer's browser POSTs a signed form to PayFast; PayFast then POSTs an ITN (Instant
Transaction Notification) to our notify_url. Signature rules follow PayFast's own PHP SDK
(github.com/Payfast/payfast-php-sdk, lib/Auth.php and lib/PaymentIntegrations/Notification.php):
non-empty fields in the fixed order below, values trimmed and PHP-urlencoded, the passphrase
appended last, MD5 (lowercase hex).
"""

import hashlib
import hmac
from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import Decimal
from urllib.parse import quote_plus

import httpx

from app.core.config import get_settings

# The order PayFast builds the signature in (payment form fields we may send).
FIELD_ORDER = (
    "merchant_id",
    "merchant_key",
    "return_url",
    "cancel_url",
    "notify_url",
    "name_first",
    "name_last",
    "email_address",
    "cell_number",
    "m_payment_id",
    "amount",
    "item_name",
    "item_description",
    "custom_int1",
    "custom_int2",
    "custom_int3",
    "custom_int4",
    "custom_int5",
    "custom_str1",
    "custom_str2",
    "custom_str3",
    "custom_str4",
    "custom_str5",
    "email_confirmation",
    "confirmation_address",
    "payment_method",
    # Recurring billing (subscriptions)
    "subscription_type",
    "billing_date",
    "recurring_amount",
    "frequency",
    "cycles",
    "subscription_notify_email",
    "subscription_notify_webhook",
    "subscription_notify_buyer",
)

# Subscription settings: 1 = subscription, 3 = monthly, 0 cycles = until cancelled.
SUBSCRIPTION = "1"
MONTHLY = "3"


class PayFastError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def base_url(sandbox: bool) -> str:
    s = get_settings()
    return (s.payfast_sandbox_base if sandbox else s.payfast_live_base).rstrip("/")


def process_url(sandbox: bool) -> str:
    return base_url(sandbox) + "/eng/process"


def php_urlencode(value: str) -> str:
    """PHP's urlencode(): spaces as '+', uppercase %XX, and '~' encoded too."""
    return quote_plus(value, safe="").replace("~", "%7E")


def amount_str(amount: Decimal) -> str:
    return f"{amount.quantize(Decimal('0.01'))}"


def form_signature(fields: dict[str, str], passphrase: str | None) -> str:
    parts = [
        f"{k}={php_urlencode(str(fields[k]).strip())}"
        for k in FIELD_ORDER
        if fields.get(k) not in (None, "")
    ]
    if passphrase and passphrase.strip():
        parts.append(f"passphrase={php_urlencode(passphrase.strip())}")
    return hashlib.md5("&".join(parts).encode(), usedforsecurity=False).hexdigest()


def itn_param_string(pairs: Iterable[tuple[str, str]]) -> str:
    """The ITN fields as received, in order, up to (not including) 'signature'."""
    out = []
    for key, value in pairs:
        if key == "signature":
            break
        out.append(f"{key}={php_urlencode(value)}")
    return "&".join(out)


def itn_signature_valid(pairs: list[tuple[str, str]], passphrase: str | None) -> bool:
    received = dict(pairs).get("signature", "")
    base = itn_param_string(pairs)
    if passphrase and passphrase.strip():
        base += f"&passphrase={php_urlencode(passphrase.strip())}"
    expected = hashlib.md5(base.encode(), usedforsecurity=False).hexdigest()
    return bool(received) and hmac.compare_digest(expected, received.lower())


async def confirm_with_payfast(pairs: list[tuple[str, str]], sandbox: bool) -> bool:
    """Server-to-server check: PayFast answers 'VALID' only for notifications it really sent."""
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=10)) as client:
            r = await client.post(
                base_url(sandbox) + "/eng/query/validate",
                content=itn_param_string(pairs),
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
    except httpx.TransportError as exc:
        raise PayFastError("Couldn't reach PayFast to confirm the payment.") from exc
    return r.status_code == 200 and r.text.strip() == "VALID"


def api_signature(params: dict[str, str], passphrase: str) -> str:
    """PayFast REST API signature: every header and body field plus the passphrase, sorted by
    name, PHP-urlencoded, MD5."""
    merged = {**params, "passphrase": passphrase.strip()}
    base = "&".join(f"{k}={php_urlencode(str(merged[k]).strip())}" for k in sorted(merged))
    return hashlib.md5(base.encode(), usedforsecurity=False).hexdigest()


async def cancel_subscription(
    token: str, *, merchant_id: str, passphrase: str, sandbox: bool
) -> None:
    """Stop a recurring billing subscription (PUT /subscriptions/{token}/cancel)."""
    headers = {
        "merchant-id": merchant_id,
        "version": "v1",
        "timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S+00:00"),
    }
    headers["signature"] = api_signature(headers, passphrase)
    url = f"{get_settings().payfast_api_base.rstrip('/')}/subscriptions/{token}/cancel"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=10)) as client:
            r = await client.put(
                url, headers=headers, params={"testing": "true"} if sandbox else None
            )
    except httpx.TransportError as exc:
        raise PayFastError("Couldn't reach PayFast. Please try again.") from exc
    if r.status_code >= 400:
        raise PayFastError(f"PayFast couldn't cancel the subscription ({r.status_code}).")
