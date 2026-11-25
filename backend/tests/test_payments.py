"""Online payments (milestone 8): Yoco and PayFast links, webhooks and reconciliation."""

import base64
import hashlib
import hmac
import json
import time
import uuid
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.integrations import payfast, yoco
from app.models import PaymentAccount
from app.services import share_links
from tests.conftest import onboard

WEBHOOK_SECRET = "whsec_" + base64.b64encode(b"yoco-test-signing-key-32-bytes!!").decode()
PF = {"merchant_id": "10000100", "merchant_key": "46f0cd694581a", "passphrase": "jt7NOE43FZPn"}


def _md5(data: bytes) -> str:
    """PayFast's signatures are MD5 (their scheme, not our choice)."""
    return hashlib.md5(data, usedforsecurity=False).hexdigest()


# --- fakes ----------------------------------------------------------------------------


class FakeYoco:
    def __init__(self) -> None:
        self.checkouts: list[dict[str, Any]] = []
        self.deleted: list[str] = []

    async def register_webhook(self, secret_key: str, *, name: str, url: str) -> dict[str, Any]:
        if secret_key == "sk_bad_key_123":
            raise yoco.YocoError("Yoco didn't accept that secret key.", status=403)
        self.url = url
        return {"id": "sub_123", "mode": "test", "secret": WEBHOOK_SECRET}

    async def delete_webhook(self, secret_key: str, webhook_id: str) -> None:
        self.deleted.append(webhook_id)

    async def create_checkout(self, secret_key: str, **kw: Any) -> dict[str, Any]:
        n = len(self.checkouts) + 1
        self.checkouts.append(kw)
        return {
            "id": f"ch_{n}",
            "redirectUrl": f"https://c.yoco.com/checkout/ch_{n}",
            "processingMode": "test",
            "status": "created",
        }


@pytest.fixture
def fake_yoco(monkeypatch: pytest.MonkeyPatch) -> FakeYoco:
    fake = FakeYoco()
    for name in ("register_webhook", "delete_webhook", "create_checkout"):
        monkeypatch.setattr(yoco, name, getattr(fake, name))
    return fake


@pytest.fixture(autouse=True)
def fast_pdfs(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _pdf(*args: Any, **kwargs: Any) -> bytes:
        return b"%PDF-1.7 fake"

    from app.services import rendering

    monkeypatch.setattr(rendering, "render_pdf", _pdf)


async def _invoice(
    client: httpx.AsyncClient, amount: str = "1000", send: bool = True
) -> dict[str, Any]:
    c = (
        await client.post(
            "/api/v1/customers",
            json={
                "name": "Khumalo Construction",
                "address": "1 Main Rd",
                "phone_whatsapp": "0821234567",
            },
        )
    ).json()
    body = {
        "customer_id": c["id"],
        "lines": [{"description": "Work", "unit_price": amount, "vat_applicable": False}],
    }
    inv = (await client.post("/api/v1/invoices", json=body)).json()
    if send:
        inv = (await client.post(f"/api/v1/invoices/{inv['id']}/send")).json()
    return inv  # type: ignore[no-any-return]


def _token(inv: dict[str, Any]) -> str:
    return share_links.make_token("invoice", uuid.UUID(inv["id"]))


def _yoco_event(
    checkout_id: str, amount_cents: int, *, mode: str = "test", pid: str = "p_1"
) -> dict[str, Any]:
    return {
        "id": "evt_1",
        "type": "payment.succeeded",
        "createdDate": "2026-11-25T08:00:00Z",
        "payload": {
            "id": pid,
            "amount": amount_cents,
            "currency": "ZAR",
            "mode": mode,
            "status": "succeeded",
            "type": "payment",
            "createdDate": "2026-11-25T08:00:00.000Z",
            "metadata": {"checkoutId": checkout_id},
        },
    }


def _sign_yoco(body: bytes, *, ts: int | None = None, msg_id: str = "msg_1") -> dict[str, str]:
    ts = ts or int(time.time())
    key = base64.b64decode(WEBHOOK_SECRET.removeprefix("whsec_"))
    sig = base64.b64encode(
        hmac.new(key, f"{msg_id}.{ts}.".encode() + body, hashlib.sha256).digest()
    )
    return {
        "webhook-id": msg_id,
        "webhook-timestamp": str(ts),
        "webhook-signature": f"v1,{sig.decode()}",
        "content-type": "application/json",
    }


async def _post_yoco(
    client: httpx.AsyncClient, biz_id: str, event: dict[str, Any], **kw: Any
) -> httpx.Response:
    body = json.dumps(event).encode()
    return await client.post(
        f"/api/v1/webhooks/yoco/{biz_id}", content=body, headers=_sign_yoco(body, **kw)
    )


# --- pure pieces ----------------------------------------------------------------------


def test_php_urlencode_matches_php() -> None:
    assert payfast.php_urlencode("Invoice INV-000001") == "Invoice+INV-000001"
    assert payfast.php_urlencode("a~b@c/d:e") == "a%7Eb%40c%2Fd%3Ae"
    assert payfast.php_urlencode("Mokoena & Sons") == "Mokoena+%26+Sons"
    assert payfast.amount_str(Decimal("1000")) == "1000.00"


def test_payfast_form_signature_uses_fixed_order_and_skips_empty() -> None:
    fields = {
        "amount": "100.00",
        "merchant_key": PF["merchant_key"],
        "merchant_id": PF["merchant_id"],
        "item_name": "Invoice INV-1",
        "name_first": "",
    }
    expected_string = (
        f"merchant_id={PF['merchant_id']}&merchant_key={PF['merchant_key']}&amount=100.00"
        f"&item_name=Invoice+INV-1&passphrase={PF['passphrase']}"
    )
    assert payfast.form_signature(fields, PF["passphrase"]) == _md5(expected_string.encode())
    # No passphrase: nothing appended.
    no_pass = expected_string.rsplit("&passphrase", 1)[0]
    assert payfast.form_signature(fields, None) == _md5(no_pass.encode())


def test_payfast_itn_signature_uses_received_order() -> None:
    pairs = [
        ("m_payment_id", "x"),
        ("pf_payment_id", "1"),
        ("payment_status", "COMPLETE"),
        ("item_name", "Invoice INV-1"),
        ("amount_gross", "100.00"),
        ("custom_str1", ""),
    ]
    base = payfast.itn_param_string(pairs) + "&passphrase=" + PF["passphrase"]
    good = [*pairs, ("signature", _md5(base.encode()))]
    assert payfast.itn_signature_valid(good, PF["passphrase"])
    assert not payfast.itn_signature_valid(good, "wrong-pass")
    tampered = [("amount_gross", "1.00") if k == "amount_gross" else (k, v) for k, v in good]
    assert not payfast.itn_signature_valid(tampered, PF["passphrase"])
    assert not payfast.itn_signature_valid(pairs, PF["passphrase"])  # no signature at all


def test_yoco_signature() -> None:
    body = b'{"type":"payment.succeeded"}'
    now = 1_764_000_000
    headers = _sign_yoco(body, ts=now)
    assert yoco.verify_signature(body, headers, WEBHOOK_SECRET, now=now + 60)
    assert not yoco.verify_signature(body + b" ", headers, WEBHOOK_SECRET, now=now)
    assert not yoco.verify_signature(body, headers, WEBHOOK_SECRET, now=now + 600)  # replay
    other = "whsec_" + base64.b64encode(b"x" * 32).decode()
    assert not yoco.verify_signature(body, headers, other, now=now)
    # Several signatures (key rotation): any valid v1 passes; other versions are ignored.
    multi = {**headers, "webhook-signature": f"v2,abc v1,bogus {headers['webhook-signature']}"}
    assert yoco.verify_signature(body, multi, WEBHOOK_SECRET, now=now)
    assert not yoco.verify_signature(
        body,
        {**headers, "webhook-signature": "v2," + headers["webhook-signature"][3:]},
        WEBHOOK_SECRET,
        now=now,
    )
    assert yoco.to_cents(Decimal("1437.50")) == 143750


# --- Yoco end to end ------------------------------------------------------------------


async def test_yoco_connect_pay_and_reconcile(
    client: httpx.AsyncClient,
    fake_yoco: FakeYoco,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    biz = await onboard(client)
    r = await client.post("/api/v1/payments/yoco", json={"secret_key": "sk_test_abcdefgh1234"})
    assert r.status_code == 200, r.text
    settings = r.json()
    assert settings["preferred"] == "yoco"
    assert settings["accounts"][0]["mode"] == "test"
    assert settings["accounts"][0]["label"].endswith("…1234")
    assert fake_yoco.url.endswith(f"/api/v1/webhooks/yoco/{biz['id']}")

    # The key is stored encrypted, never as plain text.
    async with session_factory() as s:
        account = (await s.execute(select(PaymentAccount))).scalar_one()
        assert "sk_test_abcdefgh1234" not in account.credentials
        assert WEBHOOK_SECRET not in account.credentials

    inv = await _invoice(client)
    token = _token(inv)
    client.cookies.clear()  # the customer isn't signed in
    doc = (await client.get(f"/api/v1/public/documents/{token}")).json()
    assert doc["can_pay"] is True and doc["pay_provider"] == "yoco"

    pay = (await client.post(f"/api/v1/public/documents/{token}/pay")).json()
    assert pay == {
        "provider": "yoco",
        "method": "GET",
        "url": "https://c.yoco.com/checkout/ch_1",
        "fields": {},
    }
    co = fake_yoco.checkouts[0]
    assert co["amount"] == Decimal("1000.00") and co["success_url"].endswith(f"/d/{token}?paid=1")
    # Same balance: the same checkout is reused.
    again = (await client.post(f"/api/v1/public/documents/{token}/pay")).json()
    assert again["url"] == pay["url"] and len(fake_yoco.checkouts) == 1

    # Unsigned or badly signed webhooks are refused.
    body = json.dumps(_yoco_event("ch_1", 100000)).encode()
    assert (
        await client.post(f"/api/v1/webhooks/yoco/{biz['id']}", content=body)
    ).status_code == 401

    r = await _post_yoco(client, biz["id"], _yoco_event("ch_1", 100000))
    assert r.status_code == 200 and r.json() == {"result": "recorded"}
    # Delivered again (Yoco retries): recorded once.
    r = await _post_yoco(client, biz["id"], _yoco_event("ch_1", 100000), msg_id="msg_2")
    assert r.json() == {"result": "noted"}

    # Sign back in as the owner.
    r = await client.post(
        "/api/v1/auth/login", json={"email": "thandi@example.co.za", "password": "s3cure-pass"}
    )
    assert r.status_code == 200, r.text
    paid = (await client.get(f"/api/v1/invoices/{inv['id']}")).json()
    assert paid["status"] == "paid" and paid["balance"] == "0.00"
    (p,) = paid["payments"]
    assert p["method"] == "payment_link" and p["provider"] == "yoco" and p["amount"] == "1000.00"
    links = (await client.get(f"/api/v1/invoices/{inv['id']}/payment-links")).json()
    assert links[0]["status"] == "paid"
    # Nothing left to pay.
    assert (await client.post(f"/api/v1/public/documents/{token}/pay")).status_code == 409


async def test_yoco_new_link_when_balance_changes_and_test_mode_guard(
    client: httpx.AsyncClient, fake_yoco: FakeYoco
) -> None:
    biz = await onboard(client)
    await client.post("/api/v1/payments/yoco", json={"secret_key": "sk_test_abcdefgh1234"})
    inv = await _invoice(client)
    token = _token(inv)
    await client.post(f"/api/v1/public/documents/{token}/pay")
    await client.post(f"/api/v1/invoices/{inv['id']}/payments", json={"amount": "400"})
    second = (await client.post(f"/api/v1/public/documents/{token}/pay")).json()
    assert second["url"].endswith("ch_2") and fake_yoco.checkouts[1]["amount"] == Decimal("600.00")
    links = (await client.get(f"/api/v1/invoices/{inv['id']}/payment-links")).json()
    assert [link["status"] for link in links] == ["open", "superseded"]

    # A live-mode payment can't settle a test account's link (and vice versa).
    r = await _post_yoco(client, biz["id"], _yoco_event("ch_2", 60000, mode="live"))
    assert r.json() == {"result": "wrong_mode"}

    # The customer pays the *old* link anyway: money is real, so it's recorded, the excess
    # (1000 paid, 600 owed) is flagged for the owner.
    r = await _post_yoco(client, biz["id"], _yoco_event("ch_1", 100000, pid="p_old"))
    assert r.json() == {"result": "recorded"}
    inv_after = (await client.get(f"/api/v1/invoices/{inv['id']}")).json()
    assert inv_after["status"] == "paid"
    attention = (await client.get("/api/v1/payments/attention")).json()
    assert len(attention) == 1 and "Overpaid by R 400,00" in attention[0]["note"]
    r = await client.post(f"/api/v1/payments/links/{attention[0]['id']}/resolve")
    assert r.status_code == 200 and r.json()["status"] == "paid"
    assert (await client.get("/api/v1/payments/attention")).json() == []


async def test_yoco_bad_key_and_disconnect(client: httpx.AsyncClient, fake_yoco: FakeYoco) -> None:
    await onboard(client)
    r = await client.post("/api/v1/payments/yoco", json={"secret_key": "sk_bad_key_123"})
    assert r.status_code == 422 and "secret key" in r.json()["detail"]
    await client.post("/api/v1/payments/yoco", json={"secret_key": "sk_test_abcdefgh1234"})
    inv = await _invoice(client)
    await client.post(f"/api/v1/public/documents/{_token(inv)}/pay")
    r = await client.delete("/api/v1/payments/yoco")
    assert r.json()["accounts"] == [] and r.json()["preferred"] is None
    assert fake_yoco.deleted == ["sub_123"]
    links = (await client.get(f"/api/v1/invoices/{inv['id']}/payment-links")).json()
    assert links[0]["status"] == "superseded"
    assert (await client.get(f"/api/v1/public/documents/{_token(inv)}")).json()["can_pay"] is False


# --- PayFast end to end ---------------------------------------------------------------


def _itn(
    link_id: str, amount: str, status: str = "COMPLETE", merchant: str = PF["merchant_id"]
) -> str:
    pairs = [
        ("m_payment_id", link_id),
        ("pf_payment_id", "1089250"),
        ("payment_status", status),
        ("item_name", "Invoice INV-000001"),
        ("item_description", ""),
        ("amount_gross", amount),
        ("amount_fee", "-23.00"),
        ("amount_net", str(Decimal(amount) - 23)),
        ("custom_str1", ""),
        ("merchant_id", merchant),
    ]
    base = payfast.itn_param_string(pairs) + "&passphrase=" + PF["passphrase"]
    pairs.append(("signature", _md5(base.encode())))
    return urlencode(pairs)


async def test_payfast_form_and_itn(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    confirmations: list[bool] = []

    async def confirm(pairs: list[tuple[str, str]], sandbox: bool) -> bool:
        assert sandbox is True
        confirmations.append(True)
        return getattr(confirm, "answer", True)

    monkeypatch.setattr(payfast, "confirm_with_payfast", confirm)
    biz = await onboard(client)
    r = await client.post("/api/v1/payments/payfast", json={**PF, "sandbox": True})
    assert r.status_code == 200, r.text
    assert r.json()["accounts"][0]["label"] == "PayFast sandbox merchant 10000100"

    inv = await _invoice(client, "250.50")
    token = _token(inv)
    pay = (await client.post(f"/api/v1/public/documents/{token}/pay")).json()
    assert pay["method"] == "POST" and pay["url"] == "https://sandbox.payfast.co.za/eng/process"
    f = pay["fields"]
    assert f["amount"] == "250.50" and f["merchant_id"] == PF["merchant_id"]
    assert f["notify_url"].endswith(f"/api/v1/webhooks/payfast/{biz['id']}")
    sig = f.pop("signature")
    assert sig == payfast.form_signature(f, PF["passphrase"])
    link_id = f["m_payment_id"]
    hook = f"/api/v1/webhooks/payfast/{biz['id']}"
    form = {"content-type": "application/x-www-form-urlencoded"}

    # Wrong amount, wrong signature, or PayFast not confirming: nothing recorded.
    assert (await client.post(hook, content=_itn(link_id, "1.00"), headers=form)).status_code == 400
    bad = _itn(link_id, "250.50").replace("signature=", "signature=0")
    assert (await client.post(hook, content=bad, headers=form)).status_code == 401
    confirm.answer = False  # type: ignore[attr-defined]
    assert (
        await client.post(hook, content=_itn(link_id, "250.50"), headers=form)
    ).status_code == 401
    confirm.answer = True  # type: ignore[attr-defined]
    r = await client.post(hook, content=_itn(link_id, "250.50", status="CANCELLED"), headers=form)
    assert r.status_code == 200
    assert (await client.get(f"/api/v1/invoices/{inv['id']}")).json()["status"] == "sent"

    r = await client.post(hook, content=_itn(link_id, "250.50"), headers=form)
    assert r.status_code == 200 and r.text == "OK"
    paid = (await client.get(f"/api/v1/invoices/{inv['id']}")).json()
    assert paid["status"] == "paid" and paid["payments"][0]["provider"] == "payfast"
    assert paid["payments"][0]["reference"] == "PayFast 1089250"
    # PayFast resends the ITN: still one payment.
    await client.post(hook, content=_itn(link_id, "250.50"), headers=form)
    assert len((await client.get(f"/api/v1/invoices/{inv['id']}")).json()["payments"]) == 1


async def test_pay_online_shows_on_the_invoice_only_when_payable(
    client: httpx.AsyncClient, fake_yoco: FakeYoco
) -> None:
    await onboard(client)
    inv = await _invoice(client)
    html = (await client.get(f"/api/v1/invoices/{inv['id']}/html")).text
    assert "Pay online" not in html  # nothing connected yet
    await client.post("/api/v1/payments/yoco", json={"secret_key": "sk_test_abcdefgh1234"})
    html = (await client.get(f"/api/v1/invoices/{inv['id']}/html")).text
    assert "Pay online" in html and f"/d/{_token(inv)}" in html
    draft = await _invoice(client, send=False)
    assert "Pay online" not in (await client.get(f"/api/v1/invoices/{draft['id']}/html")).text
    # Drafts can't be paid even with a forged-looking link (tokens for drafts don't load).
    assert (await client.post(f"/api/v1/public/documents/{_token(draft)}/pay")).status_code == 409


async def test_payments_are_tenant_scoped(client: httpx.AsyncClient, fake_yoco: FakeYoco) -> None:
    a = await onboard(client, "a@example.co.za")
    await client.post("/api/v1/payments/yoco", json={"secret_key": "sk_test_abcdefgh1234"})
    inv = await _invoice(client)
    await client.post(f"/api/v1/public/documents/{_token(inv)}/pay")

    b = await onboard(client, "b@example.co.za")
    assert (await client.get(f"/api/v1/invoices/{inv['id']}/payment-links")).json() == []
    assert (await client.get("/api/v1/payments/settings")).json()["accounts"] == []
    # Business B has no Yoco account: a webhook posted to its URL is refused.
    r = await _post_yoco(client, b["id"], _yoco_event("ch_1", 100000))
    assert r.status_code == 404
    assert a["id"] != b["id"]


async def test_payfast_details_are_validated(client: httpx.AsyncClient) -> None:
    await onboard(client)
    r = await client.post("/api/v1/payments/payfast", json={**PF, "merchant_id": "abc"})
    assert r.status_code == 422  # merchant id must be digits
