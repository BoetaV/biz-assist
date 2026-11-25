"""Credit notes, statements, age analysis and payment reminders (API level)."""

from datetime import date, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Business
from app.services.documents import today_sa
from app.services.reminders import plan_reminders
from tests.conftest import onboard

INV = "/api/v1/invoices"
TODAY = today_sa()


async def _customer(client: httpx.AsyncClient, **extra: Any) -> str:
    body = {
        "name": "Khumalo Construction",
        "address": "1 Main Rd\nDurban",
        "phone_whatsapp": "082 123 4567",
        "whatsapp_opt_in": True,
        **extra,
    }
    return str((await client.post("/api/v1/customers", json=body)).json()["id"])


async def _invoice(
    client: httpx.AsyncClient,
    cid: str,
    amount: str,
    *,
    issued: date,
    due_in: int = 30,
    send: bool = True,
) -> dict[str, Any]:
    body = {
        "customer_id": cid,
        "issue_date": str(issued),
        "due_date": str(issued + timedelta(days=due_in)),
        "lines": [{"description": "Work", "unit_price": amount, "vat_applicable": False}],
    }
    inv = (await client.post(INV, json=body)).json()
    if send:
        inv = (await client.post(f"{INV}/{inv['id']}/send")).json()
    return inv  # type: ignore[no-any-return]


@pytest.fixture
async def cid(client: httpx.AsyncClient) -> str:
    await onboard(client)
    return await _customer(client)


# --- credit notes ---------------------------------------------------------------------


async def test_credit_note_reduces_balance(client: httpx.AsyncClient, cid: str) -> None:
    inv = await _invoice(client, cid, "1000.00", issued=TODAY)
    await client.post(f"{INV}/{inv['id']}/payments", json={"amount": "300"})

    line = [{"description": "Overcharged labour", "unit_price": "200", "vat_applicable": False}]
    r = await client.post(
        f"{INV}/{inv['id']}/credit-notes", json={"reason": "Overcharge", "lines": line}
    )
    assert r.status_code == 201, r.text
    cn = r.json()
    assert cn["number"] == "CN-000001"
    assert cn["invoice_number"] == inv["number"]
    assert cn["total"] == "200.00"

    after = (await client.get(f"{INV}/{inv['id']}")).json()
    assert (after["amount_paid"], after["amount_credited"], after["balance"]) == (
        "300.00",
        "200.00",
        "500.00",
    )
    assert after["status"] == "partially_paid"
    assert after["credit_notes"][0]["number"] == "CN-000001"

    # Can't credit more than what's still owed, or void an invoice that has credits.
    big = [{"description": "x", "unit_price": "500.01", "vat_applicable": False}]
    r = await client.post(
        f"{INV}/{inv['id']}/credit-notes", json={"reason": "Too much", "lines": big}
    )
    assert r.status_code == 422
    await client.delete(f"{INV}/{inv['id']}/payments/{after['payments'][0]['id']}")
    r = await client.post(f"{INV}/{inv['id']}/void", json={"reason": "Mistake"})
    assert r.status_code == 409

    html = (await client.get(f"/api/v1/credit-notes/{cn['id']}/html")).text
    assert "Credit Note" in html
    assert inv["number"] in html
    assert "Overcharge" in html
    pdf = await client.get(f"/api/v1/credit-notes/{cn['id']}/pdf")
    assert pdf.content.startswith(b"%PDF")


async def test_full_credit_marks_invoice_credited(client: httpx.AsyncClient, cid: str) -> None:
    inv = await _invoice(client, cid, "450.00", issued=TODAY)
    line = [{"description": "Cancelled", "unit_price": "450", "vat_applicable": False}]
    await client.post(
        f"{INV}/{inv['id']}/credit-notes", json={"reason": "Cancelled", "lines": line}
    )
    after = (await client.get(f"{INV}/{inv['id']}")).json()
    assert (after["status"], after["balance"]) == ("credited", "0.00")
    # Nothing left to pay or credit.
    assert (
        await client.post(f"{INV}/{inv['id']}/payments", json={"amount": "1"})
    ).status_code == 409
    r = await client.post(
        f"{INV}/{inv['id']}/credit-notes", json={"reason": "Again", "lines": line}
    )
    assert r.status_code == 409
    assert (await client.get(f"{INV}/summary")).json()["outstanding"] == "0.00"


async def test_credit_note_vat_and_rules(client: httpx.AsyncClient, cid: str) -> None:
    body = {"customer_id": cid, "lines": [{"description": "Job", "unit_price": "1000"}]}
    inv = (await client.post(INV, json=body)).json()
    line = [{"description": "Partial", "unit_price": "100"}]  # VAT applies: 115.00
    # Drafts can't be credited.
    r = await client.post(
        f"{INV}/{inv['id']}/credit-notes", json={"reason": "x y z", "lines": line}
    )
    assert r.status_code == 409
    await client.post(f"{INV}/{inv['id']}/send")
    assert (
        await client.post(f"{INV}/{inv['id']}/credit-notes", json={"reason": "", "lines": line})
    ).status_code == 422
    cn = (
        await client.post(
            f"{INV}/{inv['id']}/credit-notes", json={"reason": "Discount", "lines": line}
        )
    ).json()
    assert (cn["subtotal"], cn["vat_total"], cn["total"]) == ("100.00", "15.00", "115.00")
    assert (await client.get(f"{INV}/{inv['id']}")).json()["balance"] == "1035.00"


async def test_credit_notes_are_tenant_scoped(client: httpx.AsyncClient, cid: str) -> None:
    inv = await _invoice(client, cid, "100.00", issued=TODAY)
    line = [{"description": "x", "unit_price": "10", "vat_applicable": False}]
    cn = (
        await client.post(f"{INV}/{inv['id']}/credit-notes", json={"reason": "abc", "lines": line})
    ).json()
    await onboard(client, "other@example.co.za")
    assert (await client.get(f"/api/v1/credit-notes/{cn['id']}")).status_code == 404
    assert (
        await client.post(f"{INV}/{inv['id']}/credit-notes", json={"reason": "abc", "lines": line})
    ).status_code == 404
    assert (await client.get("/api/v1/credit-notes")).json()["total"] == 0


# --- statements & ageing --------------------------------------------------------------


async def test_statement(client: httpx.AsyncClient, cid: str) -> None:
    old = await _invoice(client, cid, "500.00", issued=TODAY - timedelta(days=100))
    await client.post(
        f"{INV}/{old['id']}/payments",
        json={"amount": "200", "paid_at": str(TODAY - timedelta(days=95))},
    )
    new = await _invoice(client, cid, "1000.00", issued=TODAY - timedelta(days=10))
    await client.post(f"{INV}/{new['id']}/payments", json={"amount": "400", "reference": "EFT99"})
    await _invoice(client, cid, "999.00", issued=TODAY, send=False)  # drafts don't count

    start = TODAY - timedelta(days=30)
    st = (
        await client.get(
            f"/api/v1/customers/{cid}/statement", params={"start": str(start), "end": str(TODAY)}
        )
    ).json()
    assert st["opening_balance"] == "300.00"
    assert [(ln["reference"], ln["debit"], ln["credit"], ln["balance"]) for ln in st["lines"]] == [
        (new["number"], "1000.00", "0.00", "1300.00"),
        ("EFT99", "0.00", "400.00", "900.00"),
    ]
    assert st["closing_balance"] == "900.00"
    # Old invoice: due 70 days ago -> 61-90; new one not yet due.
    assert (st["ageing"]["current"], st["ageing"]["d90"], st["ageing"]["total"]) == (
        "600.00",
        "300.00",
        "900.00",
    )

    html = (await client.get(f"/api/v1/customers/{cid}/statement/html")).text
    assert "Statement" in html and "Opening balance" in html
    pdf = await client.get(f"/api/v1/customers/{cid}/statement/pdf")
    assert pdf.content.startswith(b"%PDF")
    bad = {"start": str(TODAY), "end": str(TODAY - timedelta(days=1))}
    assert (await client.get(f"/api/v1/customers/{cid}/statement", params=bad)).status_code == 422


async def test_ageing_report(client: httpx.AsyncClient, cid: str) -> None:
    other = await _customer(client, name="Cape Fresh Foods", whatsapp_opt_in=False)
    await _invoice(client, cid, "100.00", issued=TODAY)  # current
    await _invoice(client, cid, "200.00", issued=TODAY - timedelta(days=40))  # 10 days late
    await _invoice(client, other, "50.00", issued=TODAY - timedelta(days=150))  # 120 days late
    paid = await _invoice(client, other, "70.00", issued=TODAY - timedelta(days=150))
    await client.post(f"{INV}/{paid['id']}/payments", json={"amount": "70"})

    r = (await client.get("/api/v1/debtors/ageing")).json()
    t = r["totals"]
    assert (t["current"], t["d30"], t["d120"], t["total"], t["overdue"]) == (
        "100.00",
        "200.00",
        "50.00",
        "350.00",
        "250.00",
    )
    rows = r["customers"]
    assert [x["name"] for x in rows] == [
        "Khumalo Construction",
        "Cape Fresh Foods",
    ]  # most overdue first
    assert rows[1]["days_overdue"] == 120
    assert rows[0]["invoices"] == 2


# --- reminders ------------------------------------------------------------------------


async def test_reminder_rules_and_planning(
    client: httpx.AsyncClient, cid: str, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    rules = (await client.get("/api/v1/reminder-rules")).json()
    assert [(r["days_offset"], r["tone"]) for r in rules] == [
        (-3, "friendly"),
        (7, "firm"),
        (30, "final"),
    ]

    no_consent = await _customer(client, name="Walk-in", whatsapp_opt_in=False)
    due_soon = await _invoice(client, cid, "100.00", issued=TODAY, due_in=3)  # -3 rule fires today
    late = await _invoice(client, cid, "250.00", issued=TODAY - timedelta(days=40))  # 10 days late
    await _invoice(client, no_consent, "80.00", issued=TODAY - timedelta(days=38))  # 8 days late
    await _invoice(client, cid, "60.00", issued=TODAY - timedelta(days=5))  # nothing due yet
    ancient = await _invoice(client, cid, "90.00", issued=TODAY - timedelta(days=200))  # 170 late

    reminders = (await client.get("/api/v1/reminders")).json()
    by_inv = {r["invoice_number"]: r for r in reminders}
    assert len(reminders) == 4
    # Old debt is chased too, with the latest rule it has reached (not all of them).
    assert by_inv[ancient["number"]]["tone"] == "final"
    friendly = by_inv[due_soon["number"]]
    assert (friendly["tone"], friendly["status"]) == ("friendly", "due")
    assert "is due on" in friendly["message"]
    assert "Hi Khumalo" in friendly["message"]
    assert "reference " + due_soon["number"] in friendly["message"]  # bank details included
    firm = by_inv[late["number"]]
    assert firm["tone"] == "firm" and "10 days overdue" in firm["message"]
    skipped = next(r for r in reminders if r["customer_name"] == "Walk-in")
    assert (skipped["status"], skipped["skip_reason"]) == (
        "skipped",
        "Hasn't agreed to WhatsApp messages",
    )

    # Planning again (the worker, or another page load) never duplicates.
    async with session_factory() as s:
        biz = (await s.execute(select(Business))).scalars().first()
        assert biz is not None
        assert await plan_reminders(s, biz, TODAY) == 0
    assert len((await client.get("/api/v1/reminders")).json()) == 4

    r = await client.post(f"/api/v1/reminders/{friendly['id']}/sent")
    assert r.json()["status"] == "sent" and r.json()["sent_at"]
    due = (await client.get("/api/v1/reminders", params={"status": "due"})).json()
    assert {x["id"] for x in due} == {firm["id"], by_inv[ancient["number"]]["id"]}

    # Paid invoices stop being chased.
    await client.post(f"{INV}/{late['id']}/payments", json={"amount": "250"})
    async with session_factory() as s:
        biz = (await s.execute(select(Business))).scalars().first()
        assert biz is not None
        # Day +10: only the invoice due on day +3 hits its "+7 days, firm" rule. The paid
        # invoice is no longer chased.
        assert await plan_reminders(s, biz, TODAY + timedelta(days=10)) == 1


async def test_edit_rules_and_remind_now(client: httpx.AsyncClient, cid: str) -> None:
    r = await client.put(
        "/api/v1/reminder-rules",
        json={
            "rules": [
                {"days_offset": 1, "tone": "friendly"},
                {"days_offset": 14, "tone": "firm", "active": False},
            ]
        },
    )
    assert r.status_code == 200, r.text
    assert [(x["days_offset"], x["active"]) for x in r.json()] == [(1, True), (14, False)]
    dup = {"rules": [{"days_offset": 1}, {"days_offset": 1}]}
    assert (await client.put("/api/v1/reminder-rules", json=dup)).status_code == 422

    inv = await _invoice(client, cid, "300.00", issued=TODAY - timedelta(days=75))  # 45 days late
    r = await client.post(f"{INV}/{inv['id']}/remind")
    assert r.status_code == 201
    assert r.json()["tone"] == "final"
    assert "final reminder" in r.json()["message"]
    draft = await _invoice(client, cid, "1.00", issued=TODAY, send=False)
    assert (await client.post(f"{INV}/{draft['id']}/remind")).status_code == 409
