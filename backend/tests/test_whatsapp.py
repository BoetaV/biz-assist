"""WhatsApp (milestone 7): sending rules, delivery, webhooks, inbox, share links."""

import hashlib
import hmac
import json
import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.db import get_session
from app.integrations import whatsapp as wa
from app.main import create_app
from app.models import Customer, Reminder, ReminderStatus, WhatsAppMessage
from app.services import share_links
from app.services import whatsapp as svc
from tests.conftest import onboard

WA = "/api/v1/whatsapp"
HOOK = "/api/v1/webhooks/whatsapp"
SECRET = "app-secret-for-tests"
PHONE_ID = "1234567890"


# --- fixtures -------------------------------------------------------------------------


class FakeMeta:
    """Records what would have gone to the Cloud API."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.fail: wa.WhatsAppError | None = None
        self._n = 0

    def _id(self) -> str:
        self._n += 1
        return f"wamid.TEST{self._n}"

    async def send_text(self, to: str, body: str) -> str:
        return self._record({"type": "text", "to": to, "body": body})

    async def send_document(self, to: str, media_id: str, filename: str, caption: str) -> str:
        return self._record(
            {"type": "document", "to": to, "media": media_id, "filename": filename, "body": caption}
        )

    async def send_template(
        self,
        to: str,
        name: str,
        body_params: list[str],
        *,
        document: tuple[str, str] | None = None,
        button_param: str | None = None,
        quick_replies: list[str] | None = None,
    ) -> str:
        return self._record(
            {
                "type": "template",
                "to": to,
                "name": name,
                "params": body_params,
                "document": document,
                "button": button_param,
                "quick_replies": quick_replies,
            }
        )

    async def upload_media(self, content: bytes, filename: str, mime: str = "") -> str:
        assert content.startswith(b"%PDF")
        return "media-1"

    def _record(self, entry: dict[str, Any]) -> str:
        if self.fail:
            raise self.fail
        self.sent.append(entry)
        return self._id()


@pytest.fixture
def meta(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeMeta]:
    fake = FakeMeta()
    for name in ("send_text", "send_document", "send_template", "upload_media"):
        monkeypatch.setattr(wa, name, getattr(fake, name))
    s = get_settings()
    monkeypatch.setattr(s, "whatsapp_token", "token")
    monkeypatch.setattr(s, "whatsapp_phone_number_id", PHONE_ID)
    monkeypatch.setattr(s, "whatsapp_app_secret", SECRET)
    monkeypatch.setattr(s, "whatsapp_verify_token", "verify-me")
    yield fake


@pytest.fixture
async def client(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[httpx.AsyncClient]:
    """Like the shared client, but queued messages are delivered straight away."""
    app = create_app()

    async def _session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as s:
            yield s

    async def _dispatch(message_id: uuid.UUID) -> None:
        async with session_factory() as s:
            await svc.deliver(s, message_id)

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[svc.get_dispatcher] = lambda: _dispatch
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test.local") as c:
        yield c


@pytest.fixture(autouse=True)
def fast_pdfs(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _pdf(*args: Any, **kwargs: Any) -> bytes:
        return b"%PDF-1.7 fake"

    from app.services import rendering

    for name in ("render_pdf", "render_statement_pdf", "render_report_pdf"):
        monkeypatch.setattr(rendering, name, _pdf)


async def _customer(client: httpx.AsyncClient, **extra: Any) -> dict[str, Any]:
    body = {
        "name": "Khumalo Construction",
        "contact_person": "Sipho Khumalo",
        "address": "1 Main Rd\nDurban",
        "phone_whatsapp": "082 123 4567",
        "whatsapp_opt_in": True,
        **extra,
    }
    r = await client.post("/api/v1/customers", json=body)
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


async def _invoice(client: httpx.AsyncClient, cid: str, *, send: bool = True) -> dict[str, Any]:
    body = {
        "customer_id": cid,
        "lines": [{"description": "Geyser install", "unit_price": "4500", "vat_applicable": False}],
    }
    inv = (await client.post("/api/v1/invoices", json=body)).json()
    if send:
        inv = (await client.post(f"/api/v1/invoices/{inv['id']}/send")).json()
    return inv  # type: ignore[no-any-return]


def _signed(payload: dict[str, Any]) -> tuple[bytes, dict[str, str]]:
    raw = json.dumps(payload).encode()
    sig = hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
    return raw, {"X-Hub-Signature-256": f"sha256={sig}", "Content-Type": "application/json"}


def _webhook(
    messages: list[dict[str, Any]] | None = None, statuses: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    value: dict[str, Any] = {
        "messaging_product": "whatsapp",
        "metadata": {"display_phone_number": "27871234567", "phone_number_id": PHONE_ID},
    }
    if messages:
        value["contacts"] = [{"profile": {"name": "Sipho"}, "wa_id": messages[0]["from"]}]
        value["messages"] = messages
    if statuses:
        value["statuses"] = statuses
    return {
        "object": "whatsapp_business_account",
        "entry": [{"id": "WABA", "changes": [{"field": "messages", "value": value}]}],
    }


def _text(wamid: str, body: str, frm: str = "27821234567") -> dict[str, Any]:
    ts = str(int(datetime.now(UTC).timestamp()))
    return {"from": frm, "id": wamid, "timestamp": ts, "type": "text", "text": {"body": body}}


async def _post_hook(client: httpx.AsyncClient, payload: dict[str, Any]) -> httpx.Response:
    raw, headers = _signed(payload)
    return await client.post(HOOK, content=raw, headers=headers)


# --- pure pieces ----------------------------------------------------------------------


def test_signature_check() -> None:
    raw = b'{"a":1}'
    good = "sha256=" + hmac.new(b"s", raw, hashlib.sha256).hexdigest()
    assert wa.verify_signature(raw, good, "s")
    assert not wa.verify_signature(raw + b" ", good, "s")  # body changed
    assert not wa.verify_signature(raw, good, "other")  # wrong secret
    assert not wa.verify_signature(raw, None, "s")
    assert not wa.verify_signature(raw, good.removeprefix("sha256="), "s")
    assert not wa.verify_signature(raw, good, "")  # no secret configured: reject everything


def test_share_tokens_round_trip_and_reject_tampering() -> None:
    oid = uuid.uuid4()
    token = share_links.make_token("invoice", oid)
    assert len(token) == 39
    assert share_links.parse_token(token) == ("invoice", oid)
    for bad in (token[:-1] + ("A" if token[-1] != "A" else "B"), "q" + token[1:], "", "x" * 39):
        with pytest.raises(share_links.InvalidShareTokenError):
            share_links.parse_token(bad)


def test_parse_webhook_reads_media_and_ignores_other_numbers() -> None:
    payload = _webhook(
        messages=[
            {
                "from": "27821234567",
                "id": "wamid.IMG",
                "timestamp": "1764000000",
                "type": "image",
                "image": {"id": "MEDIA9", "mime_type": "image/jpeg", "caption": "POP"},
            }
        ],
        statuses=[
            {
                "id": "wamid.X",
                "status": "failed",
                "timestamp": "1764000001",
                "errors": [{"code": 131026, "title": "Undeliverable"}],
            }
        ],
    )
    batch = wa.parse_webhook(payload, PHONE_ID)
    (m,) = batch.messages
    assert (m.phone, m.text, m.media_id, m.profile_name) == (
        "+27821234567",
        "Photo: POP",
        "MEDIA9",
        "Sipho",
    )
    assert batch.statuses[0].error and "isn't on WhatsApp" in batch.statuses[0].error
    assert wa.parse_webhook(payload, "someone-else").messages == []


def test_template_params_are_cleaned_and_windows_close() -> None:
    assert wa.clean_param("Line one\nline\ttwo     three") == "Line one line two three"
    t = svc.TEMPLATES["payment_received"]
    assert t.render(["A", "B", "R 1", "INV-1", "R 0"]).startswith("Hi A, thank you! B has")
    now = datetime.now(UTC)
    assert svc.window_open_until(now - timedelta(hours=23), now) is not None
    assert svc.window_open_until(now - timedelta(hours=25), now) is None
    assert svc.window_open_until(None, now) is None


async def test_http_layer_builds_template_and_maps_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "whatsapp_token", "token")
    monkeypatch.setattr(s, "whatsapp_phone_number_id", PHONE_ID)
    seen: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer token"
        body = json.loads(request.content)
        seen.append(body)
        if body["to"] == "27000000000":
            return httpx.Response(400, json={"error": {"code": 131026, "message": "nope"}})
        if body["to"] == "27111111111":
            return httpx.Response(429, json={"error": {"code": 130429, "message": "slow down"}})
        return httpx.Response(200, json={"messages": [{"id": "wamid.OK"}]})

    def fake_client() -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.MockTransport(handler),
            base_url="https://graph.test/v24.0/",
            headers={"Authorization": "Bearer token"},
        )

    monkeypatch.setattr(wa, "_client", fake_client)
    wamid = await wa.send_template(
        "+27821234567", "invoice_sent", ["Sipho\nK"], document=("M1", "a.pdf"), button_param="tok"
    )
    assert wamid == "wamid.OK"
    t = seen[0]["template"]
    assert seen[0]["to"] == "27821234567"
    assert [c["type"] for c in t["components"]] == ["header", "body", "button"]
    assert t["components"][1]["parameters"][0]["text"] == "Sipho K"
    assert t["components"][2]["parameters"][0]["text"] == "tok"

    with pytest.raises(wa.WhatsAppError) as e:
        await wa.send_text("+27000000000", "hi")
    assert not e.value.transient and "isn't on WhatsApp" in e.value.message
    with pytest.raises(wa.WhatsAppError) as e:
        await wa.send_text("+27111111111", "hi")
    assert e.value.transient


# --- sending rules --------------------------------------------------------------------


async def test_not_configured_is_a_clear_503(client: httpx.AsyncClient) -> None:
    await onboard(client)
    c = await _customer(client)
    inv = await _invoice(client, c["id"])
    r = await client.post(f"{WA}/send", json={"kind": "invoice", "id": inv["id"]})
    assert r.status_code == 503
    assert (await client.get(f"{WA}/status")).json()["enabled"] is False


async def test_send_invoice_as_template_then_track_receipts(
    client: httpx.AsyncClient, meta: FakeMeta
) -> None:
    await onboard(client)
    c = await _customer(client)
    inv = await _invoice(client, c["id"])

    r = await client.post(f"{WA}/send", json={"kind": "invoice", "id": inv["id"]})
    assert r.status_code == 201, r.text
    queued = r.json()
    assert queued["status"] == "queued" and queued["kind"] == "template"

    (sent,) = meta.sent
    assert sent["name"] == "invoice_sent" and sent["to"] == "+27821234567"
    assert sent["params"][0] == "Sipho" and sent["params"][2] == inv["number"]
    assert sent["document"] == ("media-1", sent["document"][1])
    assert share_links.parse_token(sent["button"]) == ("invoice", uuid.UUID(inv["id"]))

    msg = (await client.get(f"{WA}/messages/{queued['id']}")).json()
    assert msg["status"] == "sent"
    wamid = "wamid.TEST1"

    # Read arrives before delivered: status never goes backwards.
    await _post_hook(
        client, _webhook(statuses=[{"id": wamid, "status": "read", "timestamp": "1764000100"}])
    )
    await _post_hook(
        client, _webhook(statuses=[{"id": wamid, "status": "delivered", "timestamp": "1764000050"}])
    )
    msg = (await client.get(f"{WA}/messages/{queued['id']}")).json()
    assert msg["status"] == "read" and msg["read_at"] and msg["delivered_at"]

    history = (
        await client.get(f"{WA}/messages", params={"doc_type": "invoice", "doc_id": inv["id"]})
    ).json()
    assert [m["id"] for m in history] == [queued["id"]]


async def test_draft_invoice_is_numbered_when_sent_on_whatsapp(
    client: httpx.AsyncClient, meta: FakeMeta
) -> None:
    await onboard(client)
    c = await _customer(client)
    draft = await _invoice(client, c["id"], send=False)
    r = await client.post(f"{WA}/send", json={"kind": "invoice", "id": draft["id"]})
    assert r.status_code == 201, r.text
    inv = (await client.get(f"/api/v1/invoices/{draft['id']}")).json()
    assert inv["status"] == "sent" and inv["number"] == "INV-000001"
    assert meta.sent[0]["params"][2] == "INV-000001"


async def test_popia_no_template_without_opt_in(client: httpx.AsyncClient, meta: FakeMeta) -> None:
    await onboard(client)
    c = await _customer(client, whatsapp_opt_in=False)
    draft = await _invoice(client, c["id"], send=False)
    r = await client.post(f"{WA}/send", json={"kind": "invoice", "id": draft["id"]})
    assert r.status_code == 409 and "agreed" in r.json()["detail"]
    # Refused before numbering: the draft stays a draft.
    assert (await client.get(f"/api/v1/invoices/{draft['id']}")).json()["status"] == "draft"
    assert meta.sent == []

    no_phone = await _customer(client, name="No Phone", phone_whatsapp=None)
    inv = await _invoice(client, no_phone["id"])
    r = await client.post(f"{WA}/send", json={"kind": "invoice", "id": inv["id"]})
    assert r.status_code == 422


async def test_inbound_opens_the_window_for_free_replies_and_pdfs(
    client: httpx.AsyncClient, meta: FakeMeta
) -> None:
    await onboard(client)
    c = await _customer(client, whatsapp_opt_in=False)

    # Outside the window: no free text.
    r = await client.post(f"{WA}/conversations/{c['id']}/messages", json={"body": "Hello"})
    assert r.status_code == 409

    r = await _post_hook(client, _webhook(messages=[_text("wamid.IN1", "Please send my invoice")]))
    assert r.json()["messages"] == 1
    # Meta retries: the same message is stored once.
    assert (
        await _post_hook(client, _webhook(messages=[_text("wamid.IN1", "Please send my invoice")]))
    ).json()["messages"] == 0

    convos = (await client.get(f"{WA}/conversations")).json()
    assert convos[0]["customer_id"] == c["id"] and convos[0]["unread"] == 1
    assert convos[0]["window_open_until"]
    assert (await client.get(f"{WA}/status")).json()["unread"] == 1

    r = await client.post(f"{WA}/conversations/{c['id']}/messages", json={"body": "Coming up!"})
    assert r.status_code == 201, r.text
    assert meta.sent[-1] == {"type": "text", "to": "+27821234567", "body": "Coming up!"}

    # Inside the window an invoice goes as a PDF with a caption: no template, no opt-in needed.
    inv = await _invoice(client, c["id"])
    r = await client.post(f"{WA}/send", json={"kind": "invoice", "id": inv["id"]})
    assert r.status_code == 201, r.text
    assert r.json()["kind"] == "document"
    assert meta.sent[-1]["type"] == "document" and "/d/" in meta.sent[-1]["body"]

    thread = (await client.get(f"{WA}/conversations/{c['id']}")).json()
    assert [m["direction"] for m in thread["messages"]] == ["inbound", "outbound", "outbound"]
    await client.post(f"{WA}/conversations/{c['id']}/seen")
    assert (await client.get(f"{WA}/conversations")).json()[0]["unread"] == 0


async def test_stop_and_start_keywords_change_consent(
    client: httpx.AsyncClient, meta: FakeMeta, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    await onboard(client)
    c = await _customer(client)
    await _post_hook(client, _webhook(messages=[_text("wamid.S1", " stop ")]))
    assert (await client.get(f"/api/v1/customers/{c['id']}")).json()["whatsapp_opt_in"] is False
    await _post_hook(client, _webhook(messages=[_text("wamid.S2", "START")]))
    assert (await client.get(f"/api/v1/customers/{c['id']}")).json()["whatsapp_opt_in"] is True


async def test_stop_blocks_everything_even_inside_the_window(
    client: httpx.AsyncClient, meta: FakeMeta
) -> None:
    await onboard(client)
    # Never opted in: STOP must still be recorded.
    c = await _customer(client, whatsapp_opt_in=False)
    inv = await _invoice(client, c["id"])
    await _post_hook(client, _webhook(messages=[_text("wamid.ST1", "Stop")]))
    customer = (await client.get(f"/api/v1/customers/{c['id']}")).json()
    assert customer["whatsapp_opted_out_at"] is not None

    # They get one confirmation, as plain text in the window their STOP opened...
    assert meta.sent[-1]["type"] == "text" and meta.sent[-1]["to"] == "+27821234567"
    assert meta.sent[-1]["body"].startswith("You've been unsubscribed.")
    assert "Reply START" in meta.sent[-1]["body"]
    # ...and a second STOP isn't answered again.
    sent_before = len(meta.sent)
    await _post_hook(client, _webhook(messages=[_text("wamid.ST1b", "STOP")]))
    assert len(meta.sent) == sent_before

    # The window is open, but neither replies nor documents may go out.
    r = await client.post(f"{WA}/conversations/{c['id']}/messages", json={"body": "Sure?"})
    assert r.status_code == 409 and "STOP" in r.json()["detail"]
    r = await client.post(f"{WA}/send", json={"kind": "invoice", "id": inv["id"]})
    assert r.status_code == 409
    # Writing to the business again (not START) doesn't undo it.
    await _post_hook(client, _webhook(messages=[_text("wamid.ST2", "What do I owe?")]))
    r = await client.post(f"{WA}/conversations/{c['id']}/messages", json={"body": "R 500"})
    assert r.status_code == 409
    assert len(meta.sent) == sent_before

    # START opts them back in.
    await _post_hook(client, _webhook(messages=[_text("wamid.ST3", "start")]))
    customer = (await client.get(f"/api/v1/customers/{c['id']}")).json()
    assert customer["whatsapp_opted_out_at"] is None and customer["whatsapp_opt_in"] is True
    assert meta.sent[-1]["body"].startswith("You're subscribed again.")
    # Confirmations are never charged to the plan's WhatsApp allowance.
    usage = (await client.get("/api/v1/billing")).json()["usage"]
    assert next(u for u in usage if u["quota"] == "whatsapp")["used"] == 0
    r = await client.post(f"{WA}/conversations/{c['id']}/messages", json={"body": "Thanks!"})
    assert r.status_code == 201, r.text


async def test_owner_can_record_renewed_agreement_after_stop(
    client: httpx.AsyncClient, meta: FakeMeta
) -> None:
    await onboard(client)
    c = await _customer(client)
    await _post_hook(client, _webhook(messages=[_text("wamid.R1", "STOP")]))
    inv = await _invoice(client, c["id"])
    assert (
        await client.post(f"{WA}/send", json={"kind": "invoice", "id": inv["id"]})
    ).status_code == 409

    r = await client.patch(f"/api/v1/customers/{c['id']}", json={"whatsapp_opt_in": True})
    assert r.status_code == 200 and r.json()["whatsapp_opted_out_at"] is None
    assert (
        await client.post(f"{WA}/send", json={"kind": "invoice", "id": inv["id"]})
    ).status_code == 201


async def test_webhook_security(client: httpx.AsyncClient, meta: FakeMeta) -> None:
    payload = json.dumps(_webhook(messages=[_text("wamid.X", "hi")])).encode()
    assert (await client.post(HOOK, content=payload)).status_code == 401
    bad = {"X-Hub-Signature-256": "sha256=" + "0" * 64}
    assert (await client.post(HOOK, content=payload, headers=bad)).status_code == 401

    ok = await client.get(
        HOOK,
        params={"hub.mode": "subscribe", "hub.verify_token": "verify-me", "hub.challenge": "42"},
    )
    assert ok.status_code == 200 and ok.text == "42"
    nope = await client.get(
        HOOK, params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "42"}
    )
    assert nope.status_code == 403

    # Unknown numbers aren't stored anywhere.
    r = await _post_hook(client, _webhook(messages=[_text("wamid.U", "hi", frm="27999999999")]))
    assert r.json() == {"messages": 0, "unrouted": 1, "statuses": 0}


async def test_reminder_marked_sent_on_delivery_and_back_on_failure(
    client: httpx.AsyncClient, meta: FakeMeta, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    await onboard(client)
    c = await _customer(client)
    inv = await _invoice(client, c["id"])
    reminder = (await client.post(f"/api/v1/invoices/{inv['id']}/remind")).json()

    r = await client.post(f"{WA}/send", json={"kind": "reminder", "id": reminder["id"]})
    assert r.status_code == 201, r.text
    assert meta.sent[-1]["name"] == "payment_reminder"
    assert "is due on" in meta.sent[-1]["params"][4]

    async with session_factory() as s:
        row = await s.get(Reminder, uuid.UUID(reminder["id"]))
        assert row is not None and row.status is ReminderStatus.sent

    # Sending the same reminder twice is refused.
    again = await client.post(f"{WA}/send", json={"kind": "reminder", "id": reminder["id"]})
    assert again.status_code == 409

    await _post_hook(
        client,
        _webhook(
            statuses=[
                {
                    "id": "wamid.TEST1",
                    "status": "failed",
                    "timestamp": "1764000100",
                    "errors": [{"code": 131026, "title": "Undeliverable"}],
                }
            ]
        ),
    )
    async with session_factory() as s:
        row = await s.get(Reminder, uuid.UUID(reminder["id"]))
        assert row is not None and row.status is ReminderStatus.due
        msg = (await s.execute(select(WhatsAppMessage))).scalar_one()
        assert msg.status.value == "failed" and msg.error and "isn't on WhatsApp" in msg.error


async def test_receipt_and_statement(client: httpx.AsyncClient, meta: FakeMeta) -> None:
    await onboard(client)
    c = await _customer(client)
    inv = await _invoice(client, c["id"])
    paid = (
        await client.post(f"/api/v1/invoices/{inv['id']}/payments", json={"amount": "1000"})
    ).json()
    r = await client.post(f"{WA}/send", json={"kind": "receipt", "id": paid["payments"][0]["id"]})
    assert r.status_code == 201, r.text
    receipt = meta.sent[-1]
    assert receipt["name"] == "payment_received" and receipt["document"] is None
    assert receipt["params"][4].replace(chr(0xA0), " ") == "R 3 500,00"

    r = await client.post(f"{WA}/send", json={"kind": "statement", "id": c["id"]})
    assert r.status_code == 201, r.text
    assert meta.sent[-1]["name"] == "statement_sent" and meta.sent[-1]["document"]


async def test_failures_retry_then_stick(
    client: httpx.AsyncClient, meta: FakeMeta, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    await onboard(client)
    c = await _customer(client)
    inv = await _invoice(client, c["id"])
    meta.fail = wa.WhatsAppError("busy", code=130429, transient=True)
    # Final attempt in the test dispatcher: a transient error still ends as failed.
    r = await client.post(f"{WA}/send", json={"kind": "invoice", "id": inv["id"]})
    msg = (await client.get(f"{WA}/messages/{r.json()['id']}")).json()
    assert msg["status"] == "failed"

    # Before the last try, the worker gets TransientSendError and the message stays queued.
    async with session_factory() as s:
        row = (await s.execute(select(WhatsAppMessage))).scalar_one()
        row_id = row.id
        row.status = svc.WaStatus.queued
        await s.commit()
        with pytest.raises(svc.TransientSendError):
            await svc.deliver(s, row_id, final_attempt=False)
    async with session_factory() as s:
        again = await s.get(WhatsAppMessage, row_id)
        assert again is not None and again.status.value == "queued"


async def test_tenant_isolation(client: httpx.AsyncClient, meta: FakeMeta) -> None:
    await onboard(client, "a@example.co.za")
    c = await _customer(client)
    inv = await _invoice(client, c["id"])
    msg = (await client.post(f"{WA}/send", json={"kind": "invoice", "id": inv["id"]})).json()

    await onboard(client, "b@example.co.za")
    assert (await client.get(f"{WA}/messages/{msg['id']}")).status_code == 404
    assert (await client.get(f"{WA}/conversations/{c['id']}")).status_code == 404
    assert (await client.get(f"{WA}/conversations")).json() == []
    r = await client.post(f"{WA}/send", json={"kind": "invoice", "id": inv["id"]})
    assert r.status_code == 404


async def test_public_share_link(client: httpx.AsyncClient, meta: FakeMeta) -> None:
    await onboard(client)
    c = await _customer(client)
    inv = await _invoice(client, c["id"])
    token = share_links.make_token("invoice", uuid.UUID(inv["id"]))
    client.cookies.clear()  # customers aren't signed in

    doc = (await client.get(f"/api/v1/public/documents/{token}")).json()
    assert doc["number"] == inv["number"] and doc["balance"] == "4500.00"
    html = await client.get(f"/api/v1/public/documents/{token}/html")
    assert html.status_code == 200 and inv["number"] in html.text
    assert "default-src 'none'" in html.headers["content-security-policy"]
    pdf = await client.get(f"/api/v1/public/documents/{token}/pdf")
    assert pdf.headers["content-type"] == "application/pdf"

    assert (await client.get(f"/api/v1/public/documents/{token[:-2]}xx")).status_code == 404
    statement = share_links.make_token("statement", uuid.UUID(c["id"]))
    assert (await client.get(f"/api/v1/public/documents/{statement}")).json()[
        "balance"
    ] == "4500.00"


async def test_drafts_are_never_shared(client: httpx.AsyncClient) -> None:
    await onboard(client)
    c = await _customer(client)
    draft = await _invoice(client, c["id"], send=False)
    assert (await client.get(f"{WA}/share/invoice/{draft['id']}")).status_code == 409
    sent = await _invoice(client, c["id"])
    url = (await client.get(f"{WA}/share/invoice/{sent['id']}")).json()["url"]
    assert url.startswith("http://localhost:3000/d/") and len(url.rsplit("/", 1)[1]) == 39
    token = share_links.make_token("invoice", uuid.UUID(draft["id"]))
    assert (await client.get(f"/api/v1/public/documents/{token}")).status_code == 404


async def test_customer_export_includes_messages(client: httpx.AsyncClient, meta: FakeMeta) -> None:
    await onboard(client)
    c = await _customer(client)
    await _post_hook(client, _webhook(messages=[_text("wamid.E1", "Hi there")]))
    export = (await client.get(f"/api/v1/customers/{c['id']}/export")).json()
    assert export["whatsapp_messages"][0]["body"] == "Hi there"


async def test_auto_reminders_only_when_switched_on(
    client: httpx.AsyncClient, meta: FakeMeta, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    from app.services.documents import today_sa
    from app.services.reminders import plan_reminders

    biz = await onboard(client)
    c = await _customer(client)
    inv = await _invoice(client, c["id"])
    async with session_factory() as s:
        from app.models import Business

        business = await s.get(Business, uuid.UUID(biz["id"]))
        assert business is not None
        # 3 days before due is the default first rule.
        await plan_reminders(s, business, today_sa() + timedelta(days=28))
        assert await svc.queue_auto_reminders(s, today_sa()) == []  # off by default

    r = await client.patch("/api/v1/business", json={"wa_auto_reminders": True})
    assert r.status_code == 200, r.text
    assert r.json()["wa_auto_reminders"] is True
    async with session_factory() as s:
        queued = await svc.queue_auto_reminders(s, today_sa())
        assert len(queued) == 1
        assert await svc.queue_auto_reminders(s, today_sa()) == []  # not twice
        msg = await s.get(WhatsAppMessage, queued[0])
        assert msg is not None and msg.doc_label == inv["number"]
        customer = await s.get(Customer, uuid.UUID(c["id"]))
        assert customer is not None


async def test_monthly_report_goes_to_the_business_phone(
    client: httpx.AsyncClient, meta: FakeMeta, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    from app.models import Business
    from app.services import monthly_reports, reports
    from app.services.documents import today_sa

    biz = await onboard(client)
    await client.patch("/api/v1/business", json={"phone": "021 555 1234"})
    c = await _customer(client)
    await _invoice(client, c["id"])
    period = reports.period_of(today_sa())
    async with session_factory() as s:
        business = await s.get(Business, uuid.UUID(biz["id"]))
        assert business is not None
        await monthly_reports.generate(s, business, period, today_sa())
        queued = await svc.queue_monthly_reports(s, period)
        assert len(queued) == 1
        assert await svc.queue_monthly_reports(s, period) == []  # once per report
        await svc.deliver(s, queued[0])
    sent = meta.sent[-1]
    assert sent["name"] == "monthly_report" and sent["to"] == "+27215551234"
    assert sent["params"][0] == "there" and sent["document"]

    await client.patch("/api/v1/business", json={"wa_monthly_report": False})
    async with session_factory() as s:
        msg = (await s.execute(select(WhatsAppMessage))).scalar_one()
        await s.delete(msg)
        await s.commit()
        assert await svc.queue_monthly_reports(s, period) == []
