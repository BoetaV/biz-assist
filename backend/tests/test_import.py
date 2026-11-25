import httpx

from tests.conftest import onboard


async def _import(
    client: httpx.AsyncClient, kind: str, body: bytes, *, dry_run: bool = True
) -> httpx.Response:
    return await client.post(
        f"/api/v1/{kind}/import",
        params={"dry_run": str(dry_run).lower()},
        files={"file": ("list.csv", body, "text/csv")},
    )


CUSTOMERS_CSV = (
    b"Customer Name,Contact Person,E-mail,Cell,VAT No,Category,Shoe size\n"
    b"Khumalo Construction,Sipho,sipho@khumalo.co.za,082 123 4567,4987654321,VIP;Construction,9\n"
    b"Cape Fresh Foods,,orders@capefresh.co.za,,,Retail,\n"
    b",No Name,x@y.co.za,,,,\n"
    b"Bad Phone Ltd,,,12345,,,\n"
    b"Khumalo Construction (dup by email),,SIPHO@khumalo.co.za,,,,\n"
    b"\n"
    b"Sunrise Guesthouse,,,0215551234,,,\n"
)


async def test_customer_import_dry_run_then_commit(client: httpx.AsyncClient) -> None:
    await onboard(client)
    r = await _import(client, "customers", CUSTOMERS_CSV)
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["dry_run"] is True
    assert res["total_rows"] == 6  # blank line skipped
    assert res["valid"] == 3
    assert res["duplicates"] == 1
    assert res["created"] == 0
    assert res["unmapped_columns"] == ["Shoe size"]
    assert {(e["row"], e["field"]) for e in res["errors"]} == {(4, "name"), (5, "phone_whatsapp")}
    assert res["preview"][0]["phone_whatsapp"] == "+27821234567"
    assert res["preview"][0]["tags"] == ["VIP", "Construction"]
    assert (await client.get("/api/v1/customers")).json()["total"] == 0  # dry run wrote nothing

    res = (await _import(client, "customers", CUSTOMERS_CSV, dry_run=False)).json()
    assert res["created"] == 3
    customers = (await client.get("/api/v1/customers")).json()["items"]
    assert len(customers) == 3
    assert all(c["whatsapp_opt_in"] is False for c in customers)  # POPIA: never imported

    # Importing the same file again creates nothing new.
    res = (await _import(client, "customers", CUSTOMERS_CSV, dry_run=False)).json()
    assert res["created"] == 0
    assert res["duplicates"] == 4


async def test_excel_semicolon_cp1252_bom(client: httpx.AsyncClient) -> None:
    await onboard(client)
    # Excel with an SA locale: semicolon delimiter, Windows-1252 encoding, accented names.
    body = "Name;Telephone\r\nCafé Ndlovu;011 555 1234\r\n".encode("cp1252")
    res = (await _import(client, "customers", body, dry_run=False)).json()
    assert res["created"] == 1
    c = (await client.get("/api/v1/customers")).json()["items"][0]
    assert c["name"] == "Café Ndlovu"
    assert c["phone_whatsapp"] == "+27115551234"

    bom = "﻿name,email\nBOM Traders,a@b.co.za\n".encode()
    assert (await _import(client, "customers", bom, dry_run=False)).json()["created"] == 1


async def test_import_file_level_errors(client: httpx.AsyncClient) -> None:
    await onboard(client)
    r = await _import(client, "customers", b"email,phone\nx@y.co.za,0821234567\n")
    assert r.status_code == 422
    assert "name" in r.json()["detail"]
    assert (await _import(client, "customers", b"")).status_code == 422
    big = b"name\n" + b"x" * (2 * 1024 * 1024)
    assert (await _import(client, "customers", big)).status_code == 422


async def test_product_import(client: httpx.AsyncClient) -> None:
    await onboard(client)
    await client.post("/api/v1/products", json={"name": "Call-out fee", "unit_price": "450"})
    body = (
        b"Item,Description,Unit,Price excl VAT,VAT\n"
        b'Geyser install,"150L, incl. labour",job,"R 4 500,00",yes\n'
        b"Copper pipe 15mm,,m,85.5,\n"
        b"Call-out fee,,,450,yes\n"
        b"Bank charges,,,12,exempt\n"
        b"Mystery,,,,\n"
        b"Odd VAT,,,10,perhaps\n"
    )
    res = (await _import(client, "products", body, dry_run=False)).json()
    assert res["created"] == 3
    assert res["duplicates"] == 1
    assert {(e["row"], e["field"]) for e in res["errors"]} == {
        (6, "unit_price"),
        (7, "vat_applicable"),
    }

    items = {
        p["name"]: p
        for p in (await client.get("/api/v1/products", params={"limit": 50})).json()["items"]
    }
    assert items["Geyser install"]["unit_price"] == "4500.00"
    assert items["Geyser install"]["description"] == "150L, incl. labour"
    assert items["Copper pipe 15mm"]["unit"] == "m"
    assert items["Copper pipe 15mm"]["vat_applicable"] is True  # blank = default yes
    assert items["Bank charges"]["vat_applicable"] is False
    assert items["Bank charges"]["unit"] == "each"


async def test_row_errors_are_plain_language(client: httpx.AsyncClient) -> None:
    await onboard(client)
    body = b"name,email,credit limit\n,a@b.co.za,\nX,not-an-email,\nY,,-5\n"
    errors = (await _import(client, "customers", body)).json()["errors"]
    assert [(e["row"], e["message"]) for e in errors] == [
        (2, "Required"),
        (3, "Not a valid email address"),
        (4, "Can't be negative"),
    ]
