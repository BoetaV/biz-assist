"""Refunds, chargebacks, reversals and the evidence pack (milestone 16); closed sign-ups."""

import csv
import io
import json
import zipfile
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from app.core.config import get_settings
from app.integrations import yoco
from app.services import rendering
from app.services.documents import today_sa
from app.services.refunds import credit_lines
from app.services.totals import ZERO, LineInput, calculate
from tests.conftest import onboard, register
from tests.test_payments import (  # noqa: F401 - fixtures
    FakeYoco,
    _post_yoco,
    _token,
    _yoco_event,
    fake_yoco,
    fast_pdfs,
)

API = "/api/v1"
D = Decimal


# --- credit notes worth exactly the refund (pure) -----------------------------------------


def _invoice_like(*lines: tuple[str, str]) -> Any:
    rows = [
        SimpleNamespace(
            product_id=None,
            description="X",
            unit=None,
            qty=D(1),
            unit_price=D(price),
            discount_pct=ZERO,
            vat_rate=D(rate),
        )
        for price, rate in lines
    ]
    total = calculate([LineInput(r.qty, r.unit_price, ZERO, r.vat_rate) for r in rows]).total
    return SimpleNamespace(lines=rows, total=total)


def _worth(lines: list[Any], rate: str = "15") -> Decimal:
    return calculate(
        [
            LineInput(
                ln.qty, ln.unit_price, ln.discount_pct, D(rate) if ln.vat_applicable else ZERO
            )
            for ln in lines
        ]
    ).total


def test_credit_is_always_exactly_the_refund() -> None:
    plain = _invoice_like(("1000.00", "15"))
    mixed = _invoice_like(("333.33", "15"), ("120.00", "0"), ("7.77", "15"))
    unregistered = _invoice_like(("500.00", "0"))
    for inv in (plain, mixed, unregistered):
        for cents in (*range(1, 400), 9999, 12345, 33333):
            amount = D(cents) / 100
            if amount <= inv.total:
                lines = credit_lines(inv, amount, "test")
                assert _worth(lines) == amount, (inv.total, amount)
                assert all(ln.unit_price > 0 for ln in lines)
    # A full refund credits exactly what was invoiced, line by line.
    assert _worth(credit_lines(mixed, mixed.total, "all")) == mixed.total
    assert len(credit_lines(mixed, mixed.total, "all")) == 3


# --- helpers ------------------------------------------------------------------------------


async def _paid_invoice(client: httpx.AsyncClient, price: str = "1000.00") -> dict[str, Any]:
    c = await client.post(f"{API}/customers", json={"name": "Khumalo", "address": "1 Main Rd"})
    r = await client.post(
        f"{API}/invoices",
        json={
            "customer_id": c.json()["id"],
            "lines": [{"description": "Work", "unit_price": price}],
        },
    )
    inv = (await client.post(f"{API}/invoices/{r.json()['id']}/send")).json()
    r = await client.post(
        f"{API}/invoices/{inv['id']}/payments", json={"amount": inv["total"], "reference": "EFT 1"}
    )
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


async def _refund(client: httpx.AsyncClient, inv: dict[str, Any], **body: Any) -> httpx.Response:
    return await client.post(
        f"{API}/invoices/{inv['id']}/refunds",
        json={
            "payment_id": inv["payments"][0]["id"],
            "outcome": "credit",
            "reason": "Returned goods",
            **body,
        },
    )


async def _get(client: httpx.AsyncClient, inv: dict[str, Any]) -> Any:
    return (await client.get(f"{API}/invoices/{inv['id']}")).json()


# --- refunds paid back by the owner ---------------------------------------------------------


async def test_refund_with_credit_note(client: httpx.AsyncClient) -> None:
    await onboard(client)
    inv = await _paid_invoice(client)  # 1150.00 incl. VAT
    r = await _refund(client, inv, amount="230.00")
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "succeeded" and r.json()["credit_note_id"]
    now = await _get(client, inv)
    assert (now["status"], now["balance"]) == ("paid", "0.00")
    assert (now["amount_paid"], now["amount_credited"]) == ("920.00", "230.00")
    cn = (await client.get(f"{API}/credit-notes/{r.json()['credit_note_id']}")).json()
    assert (cn["subtotal"], cn["vat_total"], cn["total"]) == ("200.00", "30.00", "230.00")

    # Never more than was paid, across several refunds.
    over = await _refund(client, inv, amount="920.01")
    assert over.status_code == 422 and "920,00" in over.json()["detail"].replace("\xa0", " ")
    assert (await _refund(client, inv, amount="920.00")).status_code == 201
    done = await _get(client, inv)
    assert (done["status"], done["amount_paid"]) == ("credited", "0.00")
    assert (await _refund(client, inv, amount="1.00")).status_code == 422
    # A payment that was partly returned can't quietly be deleted.
    gone = await client.delete(f"{API}/invoices/{inv['id']}/payments/{inv['payments'][0]['id']}")
    assert gone.status_code == 409


async def test_chargeback_reopens_the_invoice_everywhere(client: httpx.AsyncClient) -> None:
    await onboard(client)
    inv = await _paid_invoice(client)
    # The bank took it back: that can't also be written off in the same step.
    bad = await _refund(client, inv, amount="1150.00", kind="chargeback", outcome="credit")
    assert bad.status_code == 422
    r = await _refund(client, inv, amount="1150.00", kind="chargeback", outcome="reopen")
    assert r.status_code == 201, r.text
    now = await _get(client, inv)
    assert (now["status"], now["balance"], now["amount_paid"]) == ("sent", "1150.00", "0.00")

    summary = (await client.get(f"{API}/invoices/summary")).json()
    assert summary["outstanding"] == "1150.00" and D(summary["paid_last_30_days"]) == 0
    cid = inv["customer"]["id"]
    st = (await client.get(f"{API}/customers/{cid}/statement")).json()
    assert st["closing_balance"] == "1150.00"
    assert [ln["kind"] for ln in st["lines"]] == ["invoice", "payment", "refund"]
    dash = (await client.get(f"{API}/reports/dashboard")).json()
    assert D(str(dash["metrics"]["collected"])) == 0
    period = {"start": today_sa().isoformat(), "end": today_sa().isoformat()}
    raw = (await client.get(f"{API}/accounting/export/payments", params=period)).content
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))[1:]
    assert sorted(row[3] for row in rows) == ["-1150.00", "1150.00"]
    # Paid again later: closed as usual.
    r = await client.post(f"{API}/invoices/{inv['id']}/payments", json={"amount": "1150.00"})
    assert r.json()["status"] == "paid"


async def test_refund_settles_a_short_delivery(client: httpx.AsyncClient) -> None:
    await onboard(client)
    inv = await _paid_invoice(client)
    dn = (await client.post(f"{API}/invoices/{inv['id']}/delivery-notes", json={})).json()
    await client.post(
        f"{API}/delivery-notes/{dn['id']}/record",
        json={"lines": [{"id": dn["lines"][0]["id"], "qty": "0.8"}]},
    )
    order = (await client.get(f"{API}/invoices/{inv['id']}/order")).json()
    assert order["credit_total"] == "230.00"
    wrong = await _refund(client, inv, amount="100.00", for_shortfall=True)
    assert wrong.status_code == 422
    r = await _refund(client, inv, amount="230.00", for_shortfall=True)
    assert r.status_code == 201, r.text
    order = (await client.get(f"{API}/invoices/{inv['id']}/order")).json()
    assert order["state"] == "closed"


# --- Yoco -----------------------------------------------------------------------------------


class FakeRefunds:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[dict[str, Any]] = []
        self.answer: Any = {"refundId": "rfd_1", "status": "succeeded"}
        monkeypatch.setattr(yoco, "refund_checkout", self.refund)

    async def refund(self, key: str, checkout_id: str, **kw: Any) -> dict[str, Any]:
        self.calls.append({"checkout": checkout_id, **kw})
        if isinstance(self.answer, Exception):
            raise self.answer
        return dict(self.answer)


async def _yoco_paid(client: httpx.AsyncClient) -> tuple[str, dict[str, Any]]:
    biz = await onboard(client)
    await client.post(f"{API}/payments/yoco", json={"secret_key": "sk_test_abcdefgh1234"})
    c = await client.post(f"{API}/customers", json={"name": "Khumalo", "address": "1 Main Rd"})
    r = await client.post(
        f"{API}/invoices",
        json={
            "customer_id": c.json()["id"],
            "lines": [{"description": "Work", "unit_price": "1000"}],
        },
    )
    inv = (await client.post(f"{API}/invoices/{r.json()['id']}/send")).json()
    await client.post(f"{API}/public/documents/{_token(inv)}/pay")
    r = await _post_yoco(client, biz["id"], _yoco_event("ch_1", 115000))
    assert r.json() == {"result": "recorded"}
    return biz["id"], await _get(client, inv)


def _event(kind: str, refund_id: str, cents: int = 115000) -> dict[str, Any]:
    return {
        "id": "evt_r",
        "type": kind,
        "payload": {
            "id": "rfd_1",
            "amount": cents,
            "mode": "test",
            "status": kind.split(".")[1],
            "failureReason": "Insufficient balance",
            "metadata": {"refundId": refund_id},
        },
    }


async def test_yoco_refund_pending_until_confirmed(
    client: httpx.AsyncClient,
    fake_yoco: FakeYoco,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeRefunds(monkeypatch)
    fake.answer = {"refundId": "rfd_1", "status": "pending"}
    biz, inv = await _yoco_paid(client)
    opts = (await client.get(f"{API}/invoices/{inv['id']}/refunds")).json()["payments"]
    assert opts[0]["automatic"] is True and opts[0]["refundable"] == "1150.00"

    r = await _refund(client, inv, amount="1150.00", through_provider=True)
    assert r.status_code == 201 and r.json()["status"] == "pending", r.text
    rid = r.json()["id"]
    assert fake.calls[0]["checkout"] == "ch_1" and fake.calls[0]["idempotency_key"] == rid
    # Nothing on the invoice changes on a promise; the money is reserved though.
    assert (await _get(client, inv))["status"] == "paid"
    assert (await _refund(client, inv, amount="1.00")).status_code == 422
    kinds = [i["kind"] for i in (await client.get(f"{API}/attention")).json()]
    assert kinds == ["refund"]

    # A notification about a different amount is refused, the right one applies once.
    wrong = await _post_yoco(client, biz, _event("refund.succeeded", rid, 999), msg_id="m1")
    assert wrong.json() == {"result": "amount_mismatch"}
    ok = await _post_yoco(client, biz, _event("refund.succeeded", rid), msg_id="m2")
    assert ok.json() == {"result": "refunded"}
    again = await _post_yoco(client, biz, _event("refund.succeeded", rid), msg_id="m3")
    assert again.json() == {"result": "noted"}
    now = await _get(client, inv)
    assert (now["status"], now["amount_paid"], now["amount_credited"]) == (
        "credited",
        "0.00",
        "1150.00",
    )
    assert len(now["credit_notes"]) == 1
    assert (await client.get(f"{API}/attention")).json() == []


async def test_yoco_refund_failures(
    client: httpx.AsyncClient,
    fake_yoco: FakeYoco,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeRefunds(monkeypatch)
    _, inv = await _yoco_paid(client)
    # A clear no: recorded as failed, the invoice is untouched, and it can be tried again.
    fake.answer = yoco.YocoError("Yoco error: not enough balance", status=400)
    r = await _refund(client, inv, amount="1150.00", through_provider=True)
    assert r.status_code == 502 and "balance" in r.json()["detail"]
    assert (await _get(client, inv))["status"] == "paid"

    # No answer at all: stays pending, and retrying uses the same idempotency key.
    fake.answer = yoco.YocoError("Couldn't reach Yoco.")
    r = await _refund(client, inv, amount="1150.00", through_provider=True, outcome="reopen")
    assert r.status_code == 201 and r.json()["status"] == "pending"
    rid = r.json()["id"]
    fake.answer = {"refundId": "rfd_9", "status": "succeeded"}
    r = await client.post(f"{API}/refunds/{rid}/retry")
    assert r.json()["status"] == "succeeded"
    assert fake.calls[-1]["idempotency_key"] == fake.calls[-2]["idempotency_key"] == rid
    now = await _get(client, inv)
    assert (now["status"], now["balance"]) == ("sent", "1150.00")
    assert (await client.post(f"{API}/refunds/{rid}/retry")).status_code == 409


async def test_yoco_says_failed_later(
    client: httpx.AsyncClient,
    fake_yoco: FakeYoco,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeRefunds(monkeypatch)
    fake.answer = {"refundId": "rfd_1", "status": "pending"}
    biz, inv = await _yoco_paid(client)
    rid = (await _refund(client, inv, amount="1150.00", through_provider=True)).json()["id"]
    r = await _post_yoco(client, biz, _event("refund.failed", rid), msg_id="m1")
    assert r.json() == {"result": "refund_failed"}
    got = (await client.get(f"{API}/invoices/{inv['id']}/refunds")).json()["refunds"][0]
    assert (got["status"], got["failure_reason"]) == ("failed", "Insufficient balance")
    assert (await _get(client, inv))["status"] == "paid"
    # The owner pays it back by EFT instead; a late "succeeded" can't take it off twice.
    assert (await _refund(client, inv, amount="1150.00")).status_code == 201
    late = await _post_yoco(client, biz, _event("refund.succeeded", rid), msg_id="m2")
    assert late.json() == {"result": "noted"}
    assert (await _get(client, inv))["amount_paid"] == "0.00"
    # A refund made in the Yoco app itself is not ours to guess about.
    stray = _event("refund.succeeded", "not-a-uuid")
    stray["payload"]["id"] = "rfd_other"
    r = await _post_yoco(client, biz, stray, msg_id="m3")
    assert r.json() == {"result": "unknown_refund"}


# --- evidence, permissions, tenants ---------------------------------------------------------


async def test_evidence_pack(client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    async def _evidence(business: Any, invoice: Any, events: Any, messages: Any) -> bytes:
        seen["events"] = [e.text for e in events]
        return b"%PDF-1.7 fake"

    async def _delivery(*a: Any) -> bytes:
        return b"%PDF-1.7 fake"

    monkeypatch.setattr(rendering, "render_evidence_pdf", _evidence)
    monkeypatch.setattr(rendering, "render_delivery_pdf", _delivery)
    await onboard(client)
    inv = await _paid_invoice(client)
    dn = (await client.post(f"{API}/invoices/{inv['id']}/delivery-notes", json={})).json()
    await client.post(f"{API}/delivery-notes/{dn['id']}/record", json={"signed_by": "Nomsa"})
    r = await client.get(f"{API}/invoices/{inv['id']}/evidence")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert names == ["1-summary.pdf", "2-INV-000001.pdf", "deliveries/DN-000001/DN-000001.pdf"]
    story = " | ".join(seen["events"])
    assert "INV-000001 issued" in story and "signed for by Nomsa" in story
    assert "paid by EFT (reference EFT 1)" in story
    # Same day: the invoice comes before its payment, though payments have no time.
    assert story.index("issued") < story.index("paid by EFT")


async def test_who_may_refund(client: httpx.AsyncClient) -> None:
    biz = await onboard(client)
    inv = await _paid_invoice(client)
    r = await client.post(
        f"{API}/team/invites", json={"email": "staff@example.co.za", "role": "staff"}
    )
    token = r.json()["url"].rsplit("/", 1)[1]
    client.cookies.clear()
    await register(client, email="staff@example.co.za")
    await client.post(f"{API}/invites/{token}/accept")
    client.headers["X-Business-Id"] = biz["id"]
    assert (await _refund(client, inv, amount="1.00")).status_code == 403
    assert (await client.get(f"{API}/invoices/{inv['id']}/evidence")).status_code == 403
    del client.headers["X-Business-Id"]

    # Another business can't see or touch any of it.
    await onboard(client, "other@example.co.za")
    for url in ("refunds", "evidence"):
        assert (await client.get(f"{API}/invoices/{inv['id']}/{url}")).status_code == 404
    assert (await _refund(client, inv, amount="1.00")).status_code == 404


# --- closing sign-ups -------------------------------------------------------------------------


async def test_closed_signups(client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    await onboard(client)
    await client.post(
        f"{API}/team/invites", json={"email": "invited@example.co.za", "role": "staff"}
    )
    monkeypatch.setattr(get_settings(), "signups_open", False)
    assert (await client.get(f"{API}/auth/signups")).json() == {"open": False}
    client.cookies.clear()
    r = await register(client, email="stranger@example.co.za")
    assert r.status_code == 403 and "isn't open" in r.json()["detail"]
    # Existing owners keep working, and people invited to a team can still join.
    r = await client.post(
        f"{API}/auth/login", json={"email": "thandi@example.co.za", "password": "s3cure-pass"}
    )
    assert r.status_code == 200
    assert (await register(client, email="Invited@example.co.za")).status_code == 201
    assert json.loads((await register(client, email="x@y.co.za")).content)["detail"]
