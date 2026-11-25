"""Bank statement import and matching (milestone 11)."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Business
from app.services.bank_matching import OpenInvoice, score, suggest
from app.services.bank_statements import (
    StatementError,
    fingerprints,
    parse_amount,
    parse_date,
    parse_statement,
)
from tests.conftest import onboard

SF = async_sessionmaker[AsyncSession]

# --- parsing --------------------------------------------------------------------------

# Account details above the header row, separate credit/debit columns, SA number formats.
CSV_WITH_PREAMBLE = b"""Account Number,62812345678
Statement Period,01/11/2026 - 24/11/2026

Date,Description,Reference,Debit,Credit,Balance
2026/11/03,MAGTAPE CREDIT,KHUMALO CONST INV-000001,,"5 420,81","10 000,00"
2026/11/04,POS PURCHASE,BUILDERS WAREHOUSE,"1 250,00",,"8 750,00"
2026/11/05,CASH DEPOSIT,ATM 123,,500.00,"9 250,00"
2026/11/05,CASH DEPOSIT,ATM 123,,500.00,"9 750,00"
,,Closing balance,,,"9 750,00"
"""

OFX = b"""OFXHEADER:100
DATA:OFXSGML
<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><BANKTRANLIST>
<STMTTRN><TRNTYPE>CREDIT
<DTPOSTED>20261110120000
<TRNAMT>1500.00<FITID>9001
<NAME>DLAMINI
<MEMO>INV 2 thanks
</STMTTRN>
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261111<TRNAMT>-99.00<FITID>9002<NAME>MONTHLY FEE
</BANKTRANLIST></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>
"""


def test_values() -> None:
    assert parse_date("2026/11/03") == date(2026, 11, 3)
    assert parse_date("03/11/2026") == date(2026, 11, 3)  # SA: day first
    assert parse_date("3 Nov 2026") == date(2026, 11, 3)
    assert parse_date("20261103") == date(2026, 11, 3)
    assert parse_date("2026-11-03T10:15:00") == date(2026, 11, 3)
    assert parse_amount("1 234,56") == Decimal("1234.56")
    assert parse_amount("(500.00)") == Decimal("-500.00")
    assert parse_amount("500.00 Dr") == Decimal("-500.00")
    assert parse_amount("500.00 Cr") == Decimal("500.00")
    assert parse_amount("-1,250.00") == Decimal("-1250.00")


def test_csv_with_preamble_and_credit_debit_columns() -> None:
    st = parse_statement(CSV_WITH_PREAMBLE)
    assert st.format == "csv"
    assert [(line.posted_on.day, line.amount) for line in st.lines] == [
        (3, Decimal("5420.81")),
        (4, Decimal("-1250.00")),
        (5, Decimal("500.00")),
        (5, Decimal("500.00")),
    ]
    assert st.lines[0].description == "MAGTAPE CREDIT KHUMALO CONST INV-000001"
    assert st.skipped_rows == 1  # the closing balance line
    # Two identical cash deposits on one day are two transactions.
    prints = fingerprints(st.lines)
    assert len(set(prints)) == 4


def test_signed_amount_semicolons() -> None:
    st = parse_statement(
        b"Transaction Date;Details;Amount\n05/11/2026;EFT Sipho;1500,00\n06/11/2026;Fee;-5,50\n"
    )
    assert [line.amount for line in st.lines] == [Decimal("1500.00"), Decimal("-5.50")]


def test_ofx() -> None:
    st = parse_statement(OFX)
    assert st.format == "ofx"
    assert [(line.amount, line.bank_id, line.description) for line in st.lines] == [
        (Decimal("1500.00"), "9001", "DLAMINI INV 2 thanks"),
        (Decimal("-99.00"), "9002", "MONTHLY FEE"),
    ]


def test_unreadable_files() -> None:
    with pytest.raises(StatementError, match="Date, Description and Amount"):
        parse_statement(b"name,email\nSipho,s@x.co.za\n")
    with pytest.raises(StatementError, match="too big"):
        parse_statement(b"x" * (2 * 1024 * 1024 + 1))


# --- matching -------------------------------------------------------------------------


def _inv(number: str, customer: str, balance: str, total: str | None = None) -> OpenInvoice:
    return OpenInvoice(uuid.uuid4(), number, customer, Decimal(balance), Decimal(total or balance))


def test_reference_in_any_spelling() -> None:
    inv = _inv("INV-000123", "Khumalo Construction", "100.00")
    for desc in ("EFT INV-000123", "inv123 thanks", "Payment INV 123", "REF:INV/000123"):
        assert score(desc, Decimal("50.00"), inv)[0] >= 60, desc
    assert score("INV-000124", Decimal("50.00"), inv)[0] == 0


def test_suggestion_rules() -> None:
    a = _inv("INV-000001", "Khumalo Construction (Pty) Ltd", "5420.81")
    b = _inv("INV-000002", "Dlamini Traders", "1500.00")
    c = _inv("INV-000003", "Naidoo & Sons", "1500.00")

    s = suggest("MAGTAPE CREDIT KHUMALO CONST INV-000001", Decimal("5420.81"), [a, b, c])
    assert s and s.invoice is a and s.confidence == "high"
    assert s.reasons == (
        "reference INV-000001",
        "amount matches what's owed",
        "name Khumalo Construction (Pty) Ltd",
    )

    # Same amount on two invoices and nothing else to go on: no guess.
    assert suggest("CASH DEPOSIT", Decimal("1500.00"), [a, b, c]) is None
    # The name settles it (medium: the owner should look).
    s = suggest("DLAMINI EFT", Decimal("1500.00"), [a, b, c])
    assert s and s.invoice is b and s.confidence == "medium"
    # More than is owed is never suggested, even with the right reference.
    assert suggest("INV-000002", Decimal("2000.00"), [b]) is None
    # Generic company words don't count as a name match.
    assert score("PTY LTD", Decimal("1.00"), a)[0] == 0


# --- through the API ------------------------------------------------------------------


async def _sent_invoice(client: httpx.AsyncClient, customer: str, price: str) -> dict[str, Any]:
    cid = (
        await client.post("/api/v1/customers", json={"name": customer, "address": "1 Main Rd"})
    ).json()["id"]
    r = await client.post(
        "/api/v1/invoices",
        json={
            "customer_id": cid,
            "lines": [{"description": "Work", "qty": "1", "unit_price": price}],
        },
    )
    inv = (await client.post(f"/api/v1/invoices/{r.json()['id']}/send")).json()
    return inv  # type: ignore[no-any-return]


def _upload(client: httpx.AsyncClient, data: bytes, name: str = "statement.csv") -> Any:
    return client.post("/api/v1/bank/imports", files={"file": (name, data, "text/csv")})


async def test_import_review_match_and_undo(client: httpx.AsyncClient) -> None:
    await onboard(client)
    inv = await _sent_invoice(client, "Khumalo Construction", "4713.75")  # 5 420,81 with VAT
    assert inv["number"] == "INV-000001" and inv["total"] == "5420.81"

    r = await _upload(client, CSV_WITH_PREAMBLE)
    assert r.status_code == 201, r.text
    assert {k: r.json()[k] for k in ("added", "duplicates", "debits_skipped", "rows_skipped")} == {
        "added": 3,
        "duplicates": 0,
        "debits_skipped": 1,
        "rows_skipped": 1,
    }
    # The same statement again adds nothing.
    again = (await _upload(client, CSV_WITH_PREAMBLE)).json()
    assert (again["added"], again["duplicates"]) == (0, 3)

    review = (await client.get("/api/v1/bank/transactions")).json()
    assert review["counts"] == {"review": 3, "matched": 0, "ignored": 0}
    eft = next(t for t in review["items"] if t["amount"] == "5420.81")
    assert eft["suggestion"]["number"] == "INV-000001"
    assert eft["suggestion"]["confidence"] == "high"
    cash = [t for t in review["items"] if t["amount"] == "500.00"]
    assert all(t["suggestion"] is None for t in cash)

    # Confirm: an EFT payment dated the day it reached the bank.
    r = await client.post(
        f"/api/v1/bank/transactions/{eft['id']}/match", json={"invoice_id": inv["id"]}
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "matched" and r.json()["invoice_number"] == "INV-000001"
    paid = (await client.get(f"/api/v1/invoices/{inv['id']}")).json()
    assert paid["status"] == "paid"
    assert paid["payments"][0]["method"] == "eft" and paid["payments"][0]["paid_at"] == "2026-11-03"
    # Can't be matched twice.
    r = await client.post(
        f"/api/v1/bank/transactions/{eft['id']}/match", json={"invoice_id": inv["id"]}
    )
    assert r.status_code == 409

    # Ignore a cash deposit, then bring it back.
    assert (await client.post(f"/api/v1/bank/transactions/{cash[0]['id']}/ignore")).json()[
        "status"
    ] == "ignored"
    counts = (await client.get("/api/v1/bank/transactions?status=ignored")).json()["counts"]
    assert counts == {"review": 1, "matched": 1, "ignored": 1}
    assert (await client.post(f"/api/v1/bank/transactions/{cash[0]['id']}/restore")).json()[
        "status"
    ] == "review"

    # Undo the match: the payment goes, the invoice is owed again.
    r = await client.post(f"/api/v1/bank/transactions/{eft['id']}/unmatch")
    assert r.json()["status"] == "review"
    assert (await client.get(f"/api/v1/invoices/{inv['id']}")).json()["status"] == "sent"


async def test_confirm_many_and_overpayment(client: httpx.AsyncClient) -> None:
    await onboard(client)
    a = await _sent_invoice(client, "Khumalo", "100.00")  # 115.00
    b = await _sent_invoice(client, "Dlamini", "100.00")
    await _upload(
        client,
        b"Date,Description,Amount\n"
        b"2026-11-05,EFT INV-000001,115.00\n"
        b"2026-11-06,EFT INV-000002,500.00\n",
    )
    items = (await client.get("/api/v1/bank/transactions")).json()["items"]
    by_amount = {t["amount"]: t["id"] for t in items}
    r = await client.post(
        "/api/v1/bank/transactions/match",
        json={"items": [[by_amount["115.00"], a["id"]], [by_amount["500.00"], b["id"]]]},
    )
    out = r.json()
    assert out["matched"] == 1
    assert out["failed"][0]["transaction_id"] == by_amount["500.00"]
    assert "more than" in out["failed"][0]["error"]


async def test_free_plan_and_tenancy(client: httpx.AsyncClient, session_factory: SF) -> None:
    biz = await onboard(client)
    await _upload(client, b"Date,Description,Amount\n2026-11-05,EFT,115.00\n")
    txn = (await client.get("/api/v1/bank/transactions")).json()["items"][0]

    # Another business can't see or touch it.
    await onboard(client, "other@example.co.za")
    assert (await client.get("/api/v1/bank/transactions")).json()["items"] == []
    assert (await client.post(f"/api/v1/bank/transactions/{txn['id']}/ignore")).status_code == 404

    # Free plan: no imports.
    async with session_factory() as s:
        other = (await client.get("/api/v1/business")).json()
        b = await s.get(Business, uuid.UUID(other["id"]))
        assert b is not None and str(b.id) != biz["id"]
        b.trial_ends_at = datetime.now(UTC) - timedelta(days=1)
        await s.commit()
    r = await _upload(client, b"Date,Description,Amount\n2026-11-05,EFT,115.00\n")
    assert r.status_code == 402 and r.json()["quota"] == "bank_import"

    r = await client.post("/api/v1/bank/imports", files={"file": ("x.csv", b"hello", "text/csv")})
    assert r.status_code == 402  # the plan is checked before the file is read
