from datetime import date, timedelta
from typing import Any

import httpx
import pytest

from app.services.documents import today_sa
from app.services.formatting import format_zar
from tests.conftest import onboard

Q, INV = "/api/v1/quotes", "/api/v1/invoices"


async def _customer(client: httpx.AsyncClient, **extra: Any) -> str:
    body = {"name": "Khumalo Construction", "address": "1 Main Rd\nDurban", **extra}
    r = await client.post("/api/v1/customers", json=body)
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _lines(*items: tuple[str, str, str]) -> list[dict[str, Any]]:
    return [{"description": d, "qty": q, "unit_price": p} for d, q, p in items]


GEYSER = _lines(("Geyser install", "1", "4500.00"), ("Copper pipe 15mm", "2.5", "85.50"))


@pytest.fixture
async def setup(client: httpx.AsyncClient) -> str:
    """A VAT-registered business with one customer; returns the customer id."""
    await onboard(client)
    return await _customer(client)


# --- quotes ---------------------------------------------------------------------------


async def test_quote_lifecycle_to_invoice(client: httpx.AsyncClient, setup: str) -> None:
    r = await client.post(Q, json={"customer_id": setup, "lines": GEYSER, "notes": "Thanks!"})
    assert r.status_code == 201, r.text
    quote = r.json()
    assert quote["status"] == "draft"
    assert quote["number"] is None
    # 4500 + 2.5 x 85.50 = 4713.75; VAT 707.0625 -> 707.06
    assert (quote["subtotal"], quote["vat_total"], quote["total"]) == (
        "4713.75",
        "707.06",
        "5420.81",
    )
    assert quote["lines"][1]["qty"] == "2.5"
    assert quote["lines"][1]["line_total"] == "213.75"
    assert quote["vat_breakdown"] == [{"rate": "15", "net": "4713.75", "vat": "707.06"}]
    assert date.fromisoformat(quote["valid_until"]) == today_sa() + timedelta(days=30)

    # Can't accept or convert a draft.
    assert (await client.post(f"{Q}/{quote['id']}/accept")).status_code == 409
    assert (await client.post(f"{Q}/{quote['id']}/convert")).status_code == 409

    sent = (await client.post(f"{Q}/{quote['id']}/send")).json()
    assert sent["status"] == "sent"
    assert sent["number"] == "QUO-000001"
    # Sent quotes are immutable.
    r = await client.put(f"{Q}/{quote['id']}", json={"customer_id": setup, "lines": GEYSER})
    assert r.status_code == 409
    assert (await client.delete(f"{Q}/{quote['id']}")).status_code == 409

    assert (await client.post(f"{Q}/{quote['id']}/accept")).json()["status"] == "accepted"

    r = await client.post(f"{Q}/{quote['id']}/convert")
    assert r.status_code == 201
    invoice = r.json()
    assert invoice["status"] == "draft"
    assert invoice["source_quote_id"] == quote["id"]
    assert invoice["total"] == "5420.81"
    assert invoice["notes"] == "Thanks!"
    assert len(invoice["lines"]) == 2

    converted = (await client.get(f"{Q}/{quote['id']}")).json()
    assert converted["status"] == "converted"
    assert converted["converted_invoice_id"] == invoice["id"]
    assert (await client.post(f"{Q}/{quote['id']}/convert")).status_code == 409

    # Deleting the draft invoice frees the quote to be converted again.
    assert (await client.delete(f"{INV}/{invoice['id']}")).status_code == 204
    assert (await client.get(f"{Q}/{quote['id']}")).json()["status"] == "accepted"


async def test_quote_expires(client: httpx.AsyncClient, setup: str) -> None:
    past = today_sa() - timedelta(days=40)
    body = {
        "customer_id": setup,
        "lines": GEYSER,
        "issue_date": str(past),
        "valid_until": str(past + timedelta(days=30)),
    }
    qid = (await client.post(Q, json=body)).json()["id"]
    assert (await client.post(f"{Q}/{qid}/send")).json()["status"] == "expired"
    items = (await client.get(Q, params={"status": "expired"})).json()["items"]
    assert [i["id"] for i in items] == [qid]
    assert (await client.get(Q, params={"status": "sent"})).json()["total"] == 0


async def test_draft_edit_and_validation(client: httpx.AsyncClient, setup: str) -> None:
    qid = (await client.post(Q, json={"customer_id": setup})).json()["id"]
    # An empty draft is fine, sending it is not.
    assert (await client.post(f"{Q}/{qid}/send")).status_code == 422

    lines = [{"description": "Labour", "qty": "3", "unit_price": "R 480,00", "discount_pct": "10"}]
    r = await client.put(f"{Q}/{qid}", json={"customer_id": setup, "lines": lines})
    assert r.status_code == 200, r.text
    assert r.json()["subtotal"] == "1296.00"  # 3 x 480 less 10%
    assert r.json()["lines"][0]["discount_pct"] == "10"

    bad = [
        {"description": "", "unit_price": "1"},
        {"description": "x", "qty": "0", "unit_price": "1"},
        {"description": "x", "unit_price": "-1"},
        {"description": "x", "unit_price": "1", "discount_pct": "101"},
    ]
    for line in bad:
        r = await client.put(f"{Q}/{qid}", json={"customer_id": setup, "lines": [line]})
        assert r.status_code == 422, line

    r = await client.post(
        Q, json={"customer_id": setup, "issue_date": "2026-11-24", "valid_until": "2026-11-01"}
    )
    assert r.status_code == 422


# --- invoices -------------------------------------------------------------------------


async def test_invoice_payments_and_status(client: httpx.AsyncClient, setup: str) -> None:
    r = await client.post(INV, json={"customer_id": setup, "lines": GEYSER})
    inv = r.json()
    assert inv["status"] == "draft"
    assert inv["balance"] == "5420.81"
    assert date.fromisoformat(inv["due_date"]) == today_sa() + timedelta(days=30)  # terms

    # No payments on drafts.
    pay = {"amount": "1000", "method": "eft", "reference": "KHUMALO-1"}
    assert (await client.post(f"{INV}/{inv['id']}/payments", json=pay)).status_code == 409

    sent = (await client.post(f"{INV}/{inv['id']}/send")).json()
    assert sent["number"] == "INV-000001"
    assert sent["status"] == "sent"

    r = await client.post(f"{INV}/{inv['id']}/payments", json=pay)
    assert r.status_code == 201
    part = r.json()
    assert part["status"] == "partially_paid"
    assert (part["amount_paid"], part["balance"]) == ("1000.00", "4420.81")

    over = {"amount": "4420.82"}
    r = await client.post(f"{INV}/{inv['id']}/payments", json=over)
    assert r.status_code == 422
    assert format_zar("4420.81") in r.json()["detail"]

    future = {"amount": "1", "paid_at": str(today_sa() + timedelta(days=1))}
    assert (await client.post(f"{INV}/{inv['id']}/payments", json=future)).status_code == 422

    paid = (await client.post(f"{INV}/{inv['id']}/payments", json={"amount": "4 420,81"})).json()
    assert paid["status"] == "paid"
    assert paid["balance"] == "0.00"
    assert len(paid["payments"]) == 2

    # Can't void with payments; removing a payment reopens the invoice.
    assert (
        await client.post(f"{INV}/{inv['id']}/void", json={"reason": "Wrong"})
    ).status_code == 409
    pid = paid["payments"][1]["id"]
    reopened = (await client.delete(f"{INV}/{inv['id']}/payments/{pid}")).json()
    assert reopened["status"] == "partially_paid"
    assert reopened["balance"] == "4420.81"


async def test_overdue_void_and_filters(client: httpx.AsyncClient, setup: str) -> None:
    old = today_sa() - timedelta(days=45)
    body = {
        "customer_id": setup,
        "lines": GEYSER,
        "issue_date": str(old),
        "due_date": str(old + timedelta(days=30)),
    }
    iid = (await client.post(INV, json=body)).json()["id"]
    overdue = (await client.post(f"{INV}/{iid}/send")).json()
    assert overdue["status"] == "overdue"
    assert overdue["days_overdue"] == 15

    draft_id = (await client.post(INV, json={"customer_id": setup, "lines": GEYSER})).json()["id"]

    ids = lambda r: [i["id"] for i in r.json()["items"]]  # noqa: E731
    assert ids(await client.get(INV, params={"status": "overdue"})) == [iid]
    assert ids(await client.get(INV, params={"status": "unpaid"})) == [iid]
    assert ids(await client.get(INV, params={"status": "draft"})) == [draft_id]
    assert ids(await client.get(INV, params={"q": "INV-000001"})) == [iid]
    assert len(ids(await client.get(INV, params={"q": "khumalo"}))) == 2

    summary = (await client.get(f"{INV}/summary")).json()
    assert summary["outstanding"] == "5420.81"
    assert summary["overdue"] == "5420.81"
    assert (summary["overdue_count"], summary["draft_count"]) == (1, 1)

    assert (await client.post(f"{INV}/{iid}/void", json={"reason": ""})).status_code == 422
    void = (await client.post(f"{INV}/{iid}/void", json={"reason": "Duplicate invoice"})).json()
    assert void["status"] == "void"
    assert void["balance"] == "0.00"
    assert (await client.get(f"{INV}/summary")).json()["outstanding"] == "0.00"


async def test_numbering_is_gap_free_and_per_business(
    client: httpx.AsyncClient, setup: str
) -> None:
    ids = [
        (await client.post(INV, json={"customer_id": setup, "lines": GEYSER})).json()["id"]
        for _ in range(4)
    ]
    # Deleting a draft never burns a number: numbers are assigned on send.
    await client.delete(f"{INV}/{ids[1]}")
    numbers = [
        (await client.post(f"{INV}/{i}/send")).json()["number"] for i in (ids[3], ids[0], ids[2])
    ]
    assert numbers == ["INV-000001", "INV-000002", "INV-000003"]
    # A failed send (already sent) doesn't consume one either.
    assert (await client.post(f"{INV}/{ids[0]}/send")).status_code == 409
    new = (await client.post(INV, json={"customer_id": setup, "lines": GEYSER})).json()["id"]
    assert (await client.post(f"{INV}/{new}/send")).json()["number"] == "INV-000004"

    # Another business starts at 1, with its own prefix.
    await onboard(client, "other@example.co.za")
    await client.patch("/api/v1/business", json={"invoice_prefix": "MP"})
    cid = await _customer(client)
    other = (await client.post(INV, json={"customer_id": cid, "lines": GEYSER})).json()["id"]
    assert (await client.post(f"{INV}/{other}/send")).json()["number"] == "MP-000001"


async def test_sars_rules(client: httpx.AsyncClient) -> None:
    await onboard(client)
    no_address = await _customer(client, name="Walk-in", address="")
    big = _lines(("Solar install", "1", "5000.00"))  # 5750 incl. VAT > R5 000
    iid = (await client.post(INV, json={"customer_id": no_address, "lines": big})).json()["id"]
    r = await client.post(f"{INV}/{iid}/send")
    assert r.status_code == 422
    assert "address" in r.json()["detail"]

    small = _lines(("Tap washer", "1", "50.00"))
    iid = (await client.post(INV, json={"customer_id": no_address, "lines": small})).json()["id"]
    assert (await client.post(f"{INV}/{iid}/send")).status_code == 200


async def test_not_vat_registered_charges_no_vat(client: httpx.AsyncClient) -> None:
    await onboard(client)
    await client.patch("/api/v1/business", json={"vat_registered": False, "vat_no": None})
    cid = await _customer(client)
    inv = (await client.post(INV, json={"customer_id": cid, "lines": GEYSER})).json()
    assert (inv["vat_total"], inv["total"]) == ("0.00", "4713.75")
    html = (await client.get(f"{INV}/{inv['id']}/html")).text
    assert "Tax Invoice" not in html
    assert ">Invoice<" in html


async def test_mixed_vat_lines(client: httpx.AsyncClient, setup: str) -> None:
    lines = [
        {"description": "Service", "unit_price": "100", "vat_applicable": True},
        {"description": "Bank fee", "unit_price": "10", "vat_applicable": False},
    ]
    inv = (await client.post(INV, json={"customer_id": setup, "lines": lines})).json()
    assert [ln["vat_rate"] for ln in inv["lines"]] == ["15", "0"]
    assert (inv["subtotal"], inv["vat_total"], inv["total"]) == ("110.00", "15.00", "125.00")


# --- isolation, rendering, references -------------------------------------------------


async def test_tenant_isolation(client: httpx.AsyncClient) -> None:
    await onboard(client, "a@example.co.za")
    a_customer = await _customer(client)
    a_product = (
        await client.post("/api/v1/products", json={"name": "P", "unit_price": "1"})
    ).json()["id"]
    a_inv = (await client.post(INV, json={"customer_id": a_customer, "lines": GEYSER})).json()["id"]
    a_quote = (await client.post(Q, json={"customer_id": a_customer, "lines": GEYSER})).json()["id"]

    await onboard(client, "b@example.co.za")
    b_customer = await _customer(client)
    for path in (f"{INV}/{a_inv}", f"{INV}/{a_inv}/pdf", f"{INV}/{a_inv}/html", f"{Q}/{a_quote}"):
        assert (await client.get(path)).status_code == 404, path
    assert (await client.post(f"{INV}/{a_inv}/send")).status_code == 404
    assert (await client.post(f"{INV}/{a_inv}/payments", json={"amount": "1"})).status_code == 404
    assert (await client.post(f"{Q}/{a_quote}/convert")).status_code == 404
    assert (await client.get(INV)).json()["total"] == 0

    # Can't bill someone else's customer, or use their products, even in a preview.
    r = await client.post(INV, json={"customer_id": a_customer, "lines": GEYSER})
    assert r.status_code == 422
    line = [{"product_id": a_product, "description": "x", "unit_price": "1"}]
    assert (
        await client.post(INV, json={"customer_id": b_customer, "lines": line})
    ).status_code == 422
    preview = await client.post(f"{INV}/preview", json={"customer_id": a_customer, "lines": GEYSER})
    assert preview.status_code == 422


async def test_preview_and_pdf(client: httpx.AsyncClient, setup: str) -> None:
    body = {
        "customer_id": setup,
        "lines": [{"description": "<script>alert(1)</script> Geyser", "unit_price": "4500"}],
        "notes": "<img src=x onerror=alert(1)>",
    }
    r = await client.post(f"{INV}/preview", json=body)
    assert r.status_code == 200
    html = r.text
    assert "Tax Invoice" in html
    assert "DRAFT" in html
    assert format_zar("5175.00") in html  # 4500 + 15%
    assert "VAT no. 4123456789" in html
    assert "<script>alert" not in html  # user content is escaped
    assert "&lt;script&gt;" in html
    assert "script-src" not in r.headers["content-security-policy"]  # i.e. scripts blocked
    assert (await client.get(INV)).json()["total"] == 0  # preview saved nothing

    iid = (await client.post(INV, json=body)).json()["id"]
    await client.post(f"{INV}/{iid}/send")
    pdf = await client.get(f"{INV}/{iid}/pdf")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")
    assert 'filename="INV-000001-' in pdf.headers["content-disposition"]

    quote_id = (await client.post(Q, json=body)).json()["id"]
    qpdf = await client.get(f"{Q}/{quote_id}/pdf", params={"download": "false"})
    assert qpdf.content.startswith(b"%PDF")
    assert qpdf.headers["content-disposition"].startswith("inline")


async def test_customer_with_documents_cannot_be_deleted(
    client: httpx.AsyncClient, setup: str
) -> None:
    await client.post(Q, json={"customer_id": setup, "lines": GEYSER})
    r = await client.delete(f"/api/v1/customers/{setup}")
    assert r.status_code == 409
    assert "SARS" in r.json()["detail"]


async def test_duplicate(client: httpx.AsyncClient, setup: str) -> None:
    lines = [{"description": "Fee", "unit_price": "10", "vat_applicable": False}]
    iid = (await client.post(INV, json={"customer_id": setup, "lines": lines})).json()["id"]
    await client.post(f"{INV}/{iid}/send")
    dup = (await client.post(f"{INV}/{iid}/duplicate")).json()
    assert dup["status"] == "draft"
    assert dup["number"] is None
    assert dup["id"] != iid
    assert dup["lines"][0]["vat_rate"] == "0"  # original VAT treatment kept


async def test_pdf_with_logo_and_blocked_resources(client: httpx.AsyncClient, setup: str) -> None:
    from tests.test_business import PNG_1PX

    r = await client.post("/api/v1/business/logo", files={"file": ("l.png", PNG_1PX, "image/png")})
    assert r.status_code == 200
    iid = (await client.post(INV, json={"customer_id": setup, "lines": GEYSER})).json()["id"]
    pdf = await client.get(f"{INV}/{iid}/pdf")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")
    assert b"/Image" in pdf.content  # the logo was embedded


def test_pdf_fetcher_refuses_anything_but_our_media() -> None:
    from app.services.rendering import _make_fetcher, _media_file

    fetcher = _make_fetcher()
    for url in (
        "file:///etc/passwd",
        "file:///C:/Windows/win.ini",
        "file:///media/../../app/core/config.py",
        "http://169.254.169.254/latest/meta-data/",
        "http://localhost:8000/api/v1/auth/me",
        "https://evil.example/logo.png",
    ):
        with pytest.raises(ValueError, match="Blocked"):
            fetcher.fetch(url)
    assert _media_file("file:///media/../../pyproject.toml") is None
