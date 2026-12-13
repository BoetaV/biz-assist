# ruff: noqa: F811 - fixtures are shared with test_whatsapp
"""Delivery notes, proof of delivery and three-way matching (milestones 13 and 14)."""

import io
import json
import uuid
from decimal import Decimal
from typing import Any

import httpx
import pytest
import segno
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.integrations import whatsapp as wa
from app.services import closure, delivery_qr, rendering
from app.services import whatsapp as wa_svc
from app.services.closure import Note, NoteLine, OrderLine
from tests.conftest import onboard
from tests.test_whatsapp import (  # noqa: F401 - fixtures
    FakeMeta,
    _post_hook,
    _webhook,
    client,
    fast_pdfs,
    meta,
)

API = "/api/v1"
SF = async_sessionmaker[AsyncSession]
D = Decimal
CUSTOMER_PHONE, DRIVER = "+27821234567", "27739998888"


# --- QR codes -------------------------------------------------------------------------


def _photo(text: str, *, angle: int = 0, size: int = 900) -> bytes:
    """A photographed page: the code is a small part of a larger, slightly turned picture."""
    buf = io.BytesIO()
    segno.make(text, error="q").save(buf, kind="png", scale=6, border=4)
    code = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
    page = Image.new("RGB", (size, int(size * 1.4)), "white")
    page.paste(code, (size - code.width - 40, 60))
    out = io.BytesIO()
    page.rotate(angle, expand=True, fillcolor="gray").save(out, "JPEG", quality=70)
    return out.getvalue()


def test_token_sign_and_verify(monkeypatch: pytest.MonkeyPatch) -> None:
    note_id = uuid.uuid4()
    token = delivery_qr.make_token(note_id)
    assert delivery_qr.parse_token(token) == note_id
    # Any change breaks it: another note's id, or a tampered signature.
    other = delivery_qr.make_token(uuid.uuid4())
    assert delivery_qr.parse_token(other[:22] + token[22:]) is None
    flipped = "A" if token[-5] != "A" else "B"
    assert delivery_qr.parse_token(token[:-5] + flipped + token[-4:]) is None
    for junk in ("", "x" * 38, "../../etc/passwd", token + "x"):
        assert delivery_qr.parse_token(junk) is None
    # Notes already printed keep working when QR_SIGNING_SECRET is introduced later.
    monkeypatch.setattr(get_settings(), "qr_signing_secret", "a-new-secret")
    assert delivery_qr.parse_token(token) == note_id
    assert delivery_qr.make_token(note_id) != token


def test_read_code_from_a_photo() -> None:
    note_id = uuid.uuid4()
    url = delivery_qr.delivery_url(note_id)
    for angle in (0, 8, 90, 180):
        assert delivery_qr.find_note_id(_photo(url, angle=angle)) == note_id, angle
    forged = url[:-4] + "AAAA"
    assert delivery_qr.find_note_id(_photo(forged)) is None
    assert delivery_qr.find_note_id(_photo("https://example.com/menu")) is None
    assert delivery_qr.find_note_id(b"not an image") is None


def test_images_are_cleaned() -> None:
    src = Image.new("RGB", (4000, 3000), "red")
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"
    buf = io.BytesIO()
    src.save(buf, "JPEG", exif=exif)
    with Image.open(io.BytesIO(delivery_qr.clean_image(buf.getvalue()))) as out:
        assert out.format == "JPEG" and max(out.size) <= delivery_qr.MAX_SIDE
        assert not out.getexif()
    with pytest.raises(delivery_qr.BadImageError):
        delivery_qr.clean_image(b"<svg onload=alert(1)>")


# --- three-way matching (pure) ----------------------------------------------------------

A, B = uuid.uuid4(), uuid.uuid4()
LINES = [OrderLine(A, D(10)), OrderLine(B, D(1))]


def _note(status: str, *lines: tuple[uuid.UUID, str | None, str], check: bool = False) -> Note:
    return Note(
        status,
        check,
        [NoteLine(i, D(d) if d is not None else None, D(c)) for i, d, c in lines],
    )


def test_closed_needs_delivery_and_payment() -> None:
    full = [_note("delivered", (A, "10", "0"), (B, "1", "0"))]
    assert closure.evaluate(LINES, full, settled=True).state == "closed"
    assert closure.evaluate(LINES, full, settled=False).state == "open"
    waiting = [_note("out_for_delivery", (A, None, "0"))]
    r = closure.evaluate(LINES, waiting, settled=True)
    assert (r.state, r.delivery) == ("open", "pending")
    # No delivery note at all (a pure service): nothing to match.
    assert closure.evaluate(LINES, [], settled=True).state == "not_tracked"
    cancelled = [_note("cancelled", (A, None, "0"))]
    assert closure.evaluate(LINES, cancelled, settled=True).state == "not_tracked"


def test_shortfalls() -> None:
    short = _note("partially_delivered", (A, "7", "0"))
    r = closure.evaluate(LINES, [short], settled=True)
    assert r.state == "needs_attention" and r.shortfall == {A: D(3)}
    # B never went on a note (labour), so it isn't missing. Delivering the rest closes it...
    assert (
        closure.evaluate(LINES, [short, _note("delivered", (A, "3", "0"))], settled=True).state
        == "closed"
    )
    # ...and while the rest is on its way, nobody needs to act.
    on_way = closure.evaluate(LINES, [short, _note("issued", (A, None, "0"))], settled=True)
    assert on_way.state == "open" and on_way.shortfall == {}
    # A credit note for the missing goods also closes it.
    credited = _note("partially_delivered", (A, "7", "3"))
    assert closure.evaluate(LINES, [credited], settled=True).state == "closed"


def test_problems_block_closing() -> None:
    disputed = [_note("disputed", (A, "10", "0"))]
    assert closure.evaluate(LINES, disputed, settled=True).delivery == "disputed"
    unchecked = [_note("delivered", (A, "10", "0"), check=True)]
    assert closure.evaluate(LINES, unchecked, settled=True).state == "needs_attention"


# --- through the API ------------------------------------------------------------------


async def _order(client: httpx.AsyncClient, **customer: Any) -> dict[str, Any]:
    r = await client.post(
        f"{API}/customers",
        json={
            "name": "Khumalo Construction",
            "contact_person": "Sipho Khumalo",
            "address": "1 Main Rd\nDurban",
            "phone_whatsapp": CUSTOMER_PHONE,
            "whatsapp_opt_in": True,
            **customer,
        },
    )
    assert r.status_code == 201, r.text
    r = await client.post(
        f"{API}/invoices",
        json={
            "customer_id": r.json()["id"],
            "lines": [
                {"description": "Cement 50kg", "qty": "10", "unit_price": "100.00"},
                {"description": "Labour", "qty": "1", "unit_price": "500.00"},
            ],
        },
    )
    sent = await client.post(f"{API}/invoices/{r.json()['id']}/send")
    assert sent.status_code == 200, sent.text
    return sent.json()  # type: ignore[no-any-return]


async def _issue(client: httpx.AsyncClient, inv: dict[str, Any], qty: str = "10") -> Any:
    r = await client.post(
        f"{API}/invoices/{inv['id']}/delivery-notes",
        json={"lines": [{"document_line_id": inv["lines"][0]["id"], "qty": qty}]},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (300, 120), (0, 0, 0, 0)).save(buf, "PNG")
    return buf.getvalue()


async def _sign(client: httpx.AsyncClient, note: dict[str, Any], **data: Any) -> httpx.Response:
    token = note["delivery_url"].rsplit("/", 1)[1]
    return await client.post(
        f"{API}/public/deliveries/{token}/sign",
        data={"data": json.dumps({"signed_by": "Nomsa Dlamini", **data})},
        files={"signature": ("s.png", _png(), "image/png")},
    )


async def _pay(client: httpx.AsyncClient, inv: dict[str, Any], amount: str) -> None:
    r = await client.post(f"{API}/invoices/{inv['id']}/payments", json={"amount": amount})
    assert r.status_code == 201, r.text


async def _state(client: httpx.AsyncClient, inv: dict[str, Any]) -> Any:
    return (await client.get(f"{API}/invoices/{inv['id']}/order")).json()


async def test_issue_rules(client: httpx.AsyncClient) -> None:
    await onboard(client)
    inv = await _order(client)
    assert (await _state(client, inv))["state"] == "not_tracked"
    line = inv["lines"][0]["id"]
    url = f"{API}/invoices/{inv['id']}/delivery-notes"
    too_many = await client.post(url, json={"lines": [{"document_line_id": line, "qty": "11"}]})
    assert too_many.status_code == 422 and "Only 10" in too_many.json()["detail"]
    stray = {"document_line_id": str(uuid.uuid4()), "qty": "1"}
    assert (await client.post(url, json={"lines": [stray]})).status_code == 422

    first = await _issue(client, inv, "6")
    assert first["number"] == "DN-000001" and first["status"] == "issued"
    assert (await _issue(client, inv, "4"))["number"] == "DN-000002"
    over = await client.post(url, json={"lines": [{"document_line_id": line, "qty": "1"}]})
    assert over.status_code == 422
    # Cancelling frees the goods; the number stays used, so numbering has no gaps.
    assert (await client.post(f"{API}/delivery-notes/{first['id']}/cancel")).status_code == 200
    assert (await _issue(client, inv, "6"))["number"] == "DN-000003"

    # A draft invoice can't be delivered against.
    draft = await client.post(
        f"{API}/invoices",
        json={
            "customer_id": inv["customer"]["id"],
            "lines": [{"description": "X", "unit_price": "1"}],
        },
    )
    r = await client.post(f"{API}/invoices/{draft.json()['id']}/delivery-notes", json={})
    assert r.status_code == 409


async def test_sign_on_screen_closes_a_paid_order(client: httpx.AsyncClient) -> None:
    await onboard(client)
    inv = await _order(client)  # (1000 + 500) + 15% = 1725.00
    note = await _issue(client, inv)
    token = note["delivery_url"].rsplit("/", 1)[1]
    cookies = dict(client.cookies)
    client.cookies.clear()  # the driver isn't a user

    page = await client.get(f"{API}/public/deliveries/{token}")
    assert page.status_code == 200 and page.json()["can_sign"] is True
    assert "1 Main Rd" in page.json()["deliver_to"]
    assert "100.00" not in page.text and CUSTOMER_PHONE not in page.text  # no prices or phone
    bad = await client.get(
        f"{API}/public/deliveries/{token[:-1]}{'A' if token[-1] != 'A' else 'B'}"
    )
    assert bad.status_code == 404

    r = await _sign(client, note, lat="-29.858681", lng="31.021839")
    assert r.status_code == 204, r.text
    assert (await _sign(client, note)).status_code == 409  # signed once
    after = (await client.get(f"{API}/public/deliveries/{token}")).json()
    assert after["can_sign"] is False and after["deliver_to"] is None

    client.cookies.update(cookies)
    got = (await client.get(f"{API}/delivery-notes/{note['id']}")).json()
    assert got["status"] == "delivered" and got["signed_by_name"] == "Nomsa Dlamini"
    assert got["captured_by"] == "screen" and got["needs_check"] is False
    assert Decimal(got["gps_lat"]) == D("-29.858681")
    assert [f["kind"] for f in got["files"]] == ["signature"]
    f = await client.get(f"{API}/delivery-notes/{note['id']}/files/{got['files'][0]['id']}")
    assert f.status_code == 200 and f.content[:2] == b"\xff\xd8"
    assert "no-store" in f.headers["cache-control"]

    assert (await _state(client, inv))["state"] == "open"
    await _pay(client, inv, "1725.00")
    assert (await _state(client, inv))["state"] == "closed"
    assert (await client.get(f"{API}/attention")).json() == []


async def test_bad_signature_files_change_nothing(client: httpx.AsyncClient) -> None:
    await onboard(client)
    note = await _issue(client, await _order(client))
    token = note["delivery_url"].rsplit("/", 1)[1]
    r = await client.post(
        f"{API}/public/deliveries/{token}/sign",
        data={"data": json.dumps({"signed_by": "Nomsa"})},
        files={"signature": ("s.png", b"<script>", "image/png")},
    )
    assert r.status_code == 422
    assert (await client.get(f"{API}/delivery-notes/{note['id']}")).json()["status"] == "issued"
    over = await _sign(client, note, lines=[{"id": note["lines"][0]["id"], "qty": "99"}])
    assert over.status_code == 422


async def test_short_delivery_credit(client: httpx.AsyncClient) -> None:
    await onboard(client)
    inv = await _order(client)
    note = await _issue(client, inv)
    r = await _sign(
        client, note, lines=[{"id": note["lines"][0]["id"], "qty": "8"}], reason="2 bags torn"
    )
    assert r.status_code == 204, r.text
    order = await _state(client, inv)
    assert order["state"] == "needs_attention" and order["delivery"] == "short"
    assert order["shortfall"][0]["qty"] == "2" and order["credit_total"] == "230.00"
    queue = (await client.get(f"{API}/attention")).json()
    assert [(i["kind"], i["amount"]) for i in queue] == [("short_delivery", "230.00")]

    # The drafted credit note: 2 x R100 + VAT, issued in one click.
    cn = await client.post(f"{API}/invoices/{inv['id']}/order/credit-shortfall")
    assert cn.status_code == 201, cn.text
    assert cn.json()["total"] == "230.00" and "DN-000001" in cn.json()["reason"]
    again = await client.post(f"{API}/invoices/{inv['id']}/order/credit-shortfall")
    assert again.status_code == 409  # never credited twice
    assert (await client.get(f"{API}/attention")).json() == []
    await _pay(client, inv, "1495.00")
    assert (await _state(client, inv))["state"] == "closed"


async def test_short_delivery_on_a_paid_invoice(client: httpx.AsyncClient) -> None:
    await onboard(client)
    inv = await _order(client)
    note = await _issue(client, inv)
    await _pay(client, inv, "1725.00")
    await _sign(client, note, lines=[{"id": note["lines"][0]["id"], "qty": "8"}])
    r = await client.post(f"{API}/invoices/{inv['id']}/order/credit-shortfall")
    assert r.status_code == 409 and "refund" in r.json()["detail"]
    # The refusal saved nothing, so the rest can still be delivered.
    assert (await _state(client, inv))["shortfall"][0]["qty"] == "2"
    rest = await _issue(client, inv, "2")
    assert (await _state(client, inv))["state"] == "open"
    await _sign(client, rest)
    assert (await _state(client, inv))["state"] == "closed"


# --- photos and replies on WhatsApp ------------------------------------------------------


def _image(wamid: str, sender: str) -> dict[str, Any]:
    return {
        "id": wamid,
        "from": sender,
        "timestamp": "1796000000",
        "type": "image",
        "image": {"id": f"media-{wamid}", "mime_type": "image/jpeg"},
    }


@pytest.fixture
def photos(
    client: httpx.AsyncClient,
    session_factory: SF,
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, bytes]:
    """Inbound photos by media id; jobs run straight away, as the worker would."""
    store: dict[str, bytes] = {}

    async def download(media_id: str) -> tuple[bytes, str]:
        return store[media_id], "image/jpeg"

    async def deliver(message_id: uuid.UUID) -> None:
        async with session_factory() as s:
            await wa_svc.deliver(s, message_id)

    async def run(job: wa_svc.PhotoJob) -> None:
        async with session_factory() as s:
            await wa_svc.process_photo(s, job, deliver)

    monkeypatch.setattr(wa, "download_media", download)
    app = client._transport.app  # type: ignore[attr-defined]
    app.dependency_overrides[wa_svc.get_photo_dispatcher] = lambda: run
    return store


async def test_driver_photo_then_customer_confirms(
    client: httpx.AsyncClient,
    meta: FakeMeta,
    photos: dict[str, bytes],
) -> None:
    await onboard(client)
    inv = await _order(client)
    note = await _issue(client, inv)
    await _pay(client, inv, "1725.00")
    photos["media-wamid.P1"] = _photo(note["delivery_url"], angle=6)

    # The driver's number is unknown; the code alone says whose delivery this is.
    r = await _post_hook(client, _webhook(messages=[_image("wamid.P1", DRIVER)]))
    assert r.status_code == 200 and r.json()["unrouted"] == 1
    got = (await client.get(f"{API}/delivery-notes/{note['id']}")).json()
    assert got["status"] == "delivered" and got["captured_by"] == "photo"
    assert got["needs_check"] is True  # nobody compared quantities yet
    assert [(f["kind"], f["source"]) for f in got["files"]] == [("photo", "whatsapp")]
    assert (await _state(client, inv))["state"] == "needs_attention"
    assert "DN-000001 has been received" in meta.sent[-2]["body"]

    # The customer is asked, with two buttons.
    ask = meta.sent[-1]
    assert ask["name"] == "delivery_confirmation" and ask["to"] == CUSTOMER_PHONE
    ok, problem = ask["quick_replies"]

    # Meta retries: the photo is stored once and nobody is asked twice.
    count = len(meta.sent)
    await _post_hook(client, _webhook(messages=[_image("wamid.P1", DRIVER)]))
    assert len(meta.sent) == count
    assert len((await client.get(f"{API}/delivery-notes/{note['id']}")).json()["files"]) == 1

    def tap(wamid: str, payload: str, sender: str = CUSTOMER_PHONE[1:]) -> dict[str, Any]:
        return {
            "id": wamid,
            "from": sender,
            "timestamp": "1796000100",
            "type": "button",
            "button": {"text": "Received", "payload": payload},
        }

    # Somebody else's tap (a forwarded message) counts for nothing.
    await _post_hook(client, _webhook(messages=[tap("wamid.T0", ok, DRIVER)]))
    assert (await _state(client, inv))["state"] == "needs_attention"
    await _post_hook(client, _webhook(messages=[tap("wamid.T1", ok)]))
    got = (await client.get(f"{API}/delivery-notes/{note['id']}")).json()
    assert got["customer_confirmed_at"] and got["needs_check"] is False
    assert (await _state(client, inv))["state"] == "closed"

    # Later they find damage: the order reopens until the owner sorts it out.
    await _post_hook(client, _webhook(messages=[tap("wamid.T2", problem)]))
    assert (await _state(client, inv))["delivery"] == "disputed"
    assert (await client.get(f"{API}/attention")).json()[0]["kind"] == "disputed"
    r = await client.post(
        f"{API}/delivery-notes/{note['id']}/resolve", json={"outcome": "Replaced one bag"}
    )
    assert r.json()["status"] == "delivered"
    assert (await _state(client, inv))["state"] == "closed"


async def test_photo_quantities_confirmed_in_the_office(
    client: httpx.AsyncClient,
    meta: FakeMeta,
    photos: dict[str, bytes],
) -> None:
    await onboard(client)
    inv = await _order(client, whatsapp_opt_in=False)  # may not be messaged
    note = await _issue(client, inv)
    photos["media-wamid.Q1"] = _photo(note["delivery_url"])
    await _post_hook(client, _webhook(messages=[_image("wamid.Q1", DRIVER)]))
    assert not [m for m in meta.sent if m["type"] == "template"]  # POPIA: not asked
    r = await client.post(
        f"{API}/delivery-notes/{note['id']}/record",
        json={"lines": [{"id": note["lines"][0]["id"], "qty": "9"}], "reason": "1 crossed out"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "partially_delivered" and r.json()["needs_check"] is False


async def test_photos_that_are_not_delivery_notes(
    client: httpx.AsyncClient,
    meta: FakeMeta,
    photos: dict[str, bytes],
) -> None:
    await onboard(client)
    await _order(client)
    plain = io.BytesIO()
    Image.new("RGB", (400, 400), "green").save(plain, "JPEG")
    photos["media-wamid.N1"] = photos["media-wamid.N2"] = plain.getvalue()
    # A customer's ordinary photo is just part of the conversation.
    await _post_hook(client, _webhook(messages=[_image("wamid.N1", CUSTOMER_PHONE[1:])]))
    assert meta.sent == []
    # A driver whose photo can't be read is told how to retake it.
    await _post_hook(client, _webhook(messages=[_image("wamid.N2", DRIVER)]))
    assert "couldn't read" in meta.sent[-1]["body"]


async def test_send_note_to_customer(
    client: httpx.AsyncClient, meta: FakeMeta, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def _pdf(*a: Any) -> bytes:
        return b"%PDF-1.7 fake"

    monkeypatch.setattr(rendering, "render_delivery_pdf", _pdf)
    await onboard(client)
    note = await _issue(client, await _order(client))
    r = await client.post(f"{API}/delivery-notes/{note['id']}/send")
    assert r.status_code == 201, r.text
    assert meta.sent[-1]["name"] == "delivery_note_sent" and meta.sent[-1]["document"]


async def test_tenants_cannot_see_each_others_deliveries(client: httpx.AsyncClient) -> None:
    await onboard(client)
    inv = await _order(client)
    note = await _issue(client, inv)
    await _sign(client, note)
    file_id = (await client.get(f"{API}/delivery-notes/{note['id']}")).json()["files"][0]["id"]

    await onboard(client, "other@example.co.za")
    base = f"{API}/delivery-notes/{note['id']}"
    for url in (
        base,
        f"{base}/pdf",
        f"{base}/files/{file_id}",
        f"{API}/invoices/{inv['id']}/order",
    ):
        assert (await client.get(url)).status_code == 404, url
    for action in ("cancel", "dispatch"):
        assert (await client.post(f"{base}/{action}")).status_code == 404
    assert (await client.post(f"{base}/record", json={})).status_code == 404
    assert (await client.get(f"{API}/delivery-notes")).json() == []
    assert (await client.get(f"{API}/attention")).json() == []
