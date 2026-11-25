"""Accountant role, VAT summary and exports (milestone 12)."""

import csv
import io
from datetime import date
from decimal import Decimal
from typing import Any

import httpx

from app.services.accounting import safe
from app.services.documents import today_sa
from tests.conftest import onboard, register

ACC = "accountant@books.co.za"


async def _sent(client: httpx.AsyncClient, cid: str, lines: list[dict[str, Any]]) -> dict[str, Any]:
    r = await client.post("/api/v1/invoices", json={"customer_id": cid, "lines": lines})
    assert r.status_code == 201, r.text
    sent = await client.post(f"/api/v1/invoices/{r.json()['id']}/send")
    assert sent.status_code == 200, sent.text
    return sent.json()  # type: ignore[no-any-return]


async def _books(client: httpx.AsyncClient) -> dict[str, Any]:
    """A VAT-registered business with a mixed-rate invoice, a plain one, a credit note and a
    draft (which must not count)."""
    biz = await onboard(client)
    cid = (
        await client.post(
            "/api/v1/customers", json={"name": "=HYPERLINK(evil)", "address": "1 Main Rd"}
        )
    ).json()["id"]
    a = await _sent(
        client,
        cid,
        [
            {"description": "Labour", "qty": "1", "unit_price": "1000.00"},
            {
                "description": "Export goods",
                "qty": "1",
                "unit_price": "200.00",
                "vat_applicable": False,
            },
        ],
    )
    await _sent(client, cid, [{"description": "Call-out", "qty": "2", "unit_price": "250.00"}])
    await client.post(
        "/api/v1/invoices",
        json={"customer_id": cid, "lines": [{"description": "Draft", "unit_price": "999.00"}]},
    )
    r = await client.post(
        f"/api/v1/invoices/{a['id']}/credit-notes",
        json={
            "reason": "Overcharged",
            "lines": [{"description": "Labour discount", "unit_price": "100.00"}],
        },
    )
    assert r.status_code == 201, r.text
    return biz


def _period() -> dict[str, str]:
    today = today_sa()
    return {"start": today.replace(day=1).isoformat(), "end": today.isoformat()}


async def test_vat_summary(client: httpx.AsyncClient) -> None:
    await _books(client)
    r = await client.get("/api/v1/accounting/vat", params=_period())
    assert r.status_code == 200, r.text
    s = r.json()
    # 15%: 1000 + 500 = 1500 net, 225 VAT. 0%: 200. Credit: 100 net, 15 VAT.
    assert [(Decimal(x["rate"]), x["net"], x["vat"], x["gross"]) for x in s["supplies"]] == [
        (Decimal(15), "1500.00", "225.00", "1725.00"),
        (Decimal(0), "200.00", "0.00", "200.00"),
    ]
    assert [(Decimal(x["rate"]), x["net"], x["vat"]) for x in s["credits"]] == [
        (Decimal(15), "100.00", "15.00")
    ]
    assert (s["standard_rated_net"], s["zero_rated_net"], s["output_vat"]) == (
        "1400.00",
        "200.00",
        "210.00",
    )
    assert (s["invoice_count"], s["credit_note_count"]) == (2, 1)

    # Another period is empty.
    r = await client.get(
        "/api/v1/accounting/vat", params={"start": "2020-01-01", "end": "2020-02-29"}
    )
    assert r.json()["invoice_count"] == 0 and r.json()["output_vat"] == "0.00"
    # Silly periods are refused.
    bad = await client.get(
        "/api/v1/accounting/vat", params={"start": "2026-02-01", "end": "2026-01-01"}
    )
    assert bad.status_code == 422


async def test_exports(client: httpx.AsyncClient) -> None:
    await _books(client)
    r = await client.get("/api/v1/accounting/export/invoices", params=_period())
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert 'filename="invoices_' in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert rows[0][:3] == ["Number", "Issue date", "Due date"]
    assert [row[0] for row in rows[1:]] == ["INV-000001", "INV-000002"]
    # A customer name that looks like a formula can't run in Excel.
    assert rows[1][4] == "'=HYPERLINK(evil)"

    lines = list(
        csv.reader(
            io.StringIO(
                (
                    await client.get("/api/v1/accounting/export/invoice-lines", params=_period())
                ).content.decode("utf-8-sig")
            )
        )
    )
    assert [(row[3], row[7]) for row in lines[1:]] == [
        ("Labour", "15"),
        ("Export goods", "0"),
        ("Call-out", "15"),
    ]
    for kind in ("credit-notes", "payments", "customers"):
        assert (
            await client.get(f"/api/v1/accounting/export/{kind}", params=_period())
        ).status_code == 200
    assert (
        await client.get("/api/v1/accounting/export/secrets", params=_period())
    ).status_code == 422


def test_safe_cells() -> None:
    assert safe("-5 off") == "'-5 off"
    assert safe("@SUM(A1)") == "'@SUM(A1)"
    assert safe(Decimal("-5")) == "-5.00"  # numbers stay numbers
    assert safe(date(2026, 11, 3)) == "2026-11-03"
    assert safe(None) == ""


async def test_accountant_is_read_only_and_free(client: httpx.AsyncClient) -> None:
    biz = await _books(client)
    # Even with the Free plan's single seat taken by the owner, an accountant can be added.
    r = await client.post("/api/v1/team/invites", json={"email": ACC, "role": "accountant"})
    assert r.status_code == 201, r.text
    token = r.json()["url"].rsplit("/", 1)[1]
    assert (await client.get("/api/v1/team")).json()["seats_used"] == 1

    client.cookies.clear()
    await register(client, email=ACC)
    assert (await client.post(f"/api/v1/invites/{token}/accept")).status_code == 200
    h = {"X-Business-Id": biz["id"]}

    # Reads work, including the accountant tools.
    assert (await client.get("/api/v1/invoices", headers=h)).status_code == 200
    assert (await client.get("/api/v1/debtors/ageing", headers=h)).status_code == 200
    assert (
        await client.get("/api/v1/accounting/vat", params=_period(), headers=h)
    ).status_code == 200
    # Nothing can be changed...
    r = await client.post("/api/v1/customers", json={"name": "X"}, headers=h)
    assert r.status_code == 403 and r.json()["detail"] == "Accountants have read-only access"
    assert (
        await client.patch("/api/v1/business", json={"name": "Mine now"}, headers=h)
    ).status_code == 403
    # ...and customers' WhatsApp conversations stay private.
    assert (await client.get("/api/v1/whatsapp/conversations", headers=h)).status_code == 403


async def test_staff_cant_use_accountant_tools(client: httpx.AsyncClient) -> None:
    biz = await onboard(client)
    r = await client.post(
        "/api/v1/team/invites", json={"email": "staff@example.co.za", "role": "staff"}
    )
    token = r.json()["url"].rsplit("/", 1)[1]
    client.cookies.clear()
    await register(client, email="staff@example.co.za")
    await client.post(f"/api/v1/invites/{token}/accept")
    r = await client.get(
        "/api/v1/accounting/vat", params=_period(), headers={"X-Business-Id": biz["id"]}
    )
    assert r.status_code == 403
