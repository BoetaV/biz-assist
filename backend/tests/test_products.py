import httpx

from tests.conftest import onboard

URL = "/api/v1/products"


async def test_crud(client: httpx.AsyncClient) -> None:
    await onboard(client)
    r = await client.post(
        URL, json={"name": "Geyser install", "unit_price": "R 4 500,00", "unit": "job"}
    )
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["unit_price"] == "4500.00"
    assert p["vat_applicable"] is True
    assert p["active"] is True

    r = await client.patch(
        f"{URL}/{p['id']}", json={"unit_price": 4750.5, "description": "Incl. labour"}
    )
    assert r.json()["unit_price"] == "4750.50"
    assert r.json()["description"] == "Incl. labour"

    r = await client.patch(f"{URL}/{p['id']}", json={"description": None, "name": None})
    assert r.json()["description"] is None
    assert r.json()["name"] == "Geyser install"

    assert (await client.delete(f"{URL}/{p['id']}")).status_code == 204
    assert (await client.get(f"{URL}/{p['id']}")).status_code == 404


async def test_validation(client: httpx.AsyncClient) -> None:
    await onboard(client)
    assert (await client.post(URL, json={"name": "X"})).status_code == 422
    assert (await client.post(URL, json={"name": "X", "unit_price": "-1"})).status_code == 422
    assert (await client.post(URL, json={"name": "X", "unit_price": "abc"})).status_code == 422
    big = {"name": "X", "unit_price": "1000000000000"}  # 13 digits + 2 decimals = 15 > 14
    assert (await client.post(URL, json=big)).status_code == 422
    r = await client.post(URL, json={"name": "X", "unit_price": "0", "unit": ""})
    assert r.status_code == 201
    assert r.json()["unit"] == "each"


async def test_archive_filter_and_search(client: httpx.AsyncClient) -> None:
    await onboard(client)
    await client.post(URL, json={"name": "Copper pipe 15mm", "unit_price": "85", "unit": "m"})
    old = (await client.post(URL, json={"name": "Old valve", "unit_price": "40"})).json()
    await client.patch(f"{URL}/{old['id']}", json={"active": False})

    names = lambda r: [p["name"] for p in r.json()["items"]]  # noqa: E731
    assert names(await client.get(URL)) == ["Copper pipe 15mm"]
    assert names(await client.get(URL, params={"status": "archived"})) == ["Old valve"]
    assert len((await client.get(URL, params={"status": "all"})).json()["items"]) == 2
    assert names(await client.get(URL, params={"q": "pipe"})) == ["Copper pipe 15mm"]
    by_price = await client.get(URL, params={"status": "all", "sort": "-unit_price"})
    assert names(by_price) == ["Copper pipe 15mm", "Old valve"]


async def test_tenant_isolation(client: httpx.AsyncClient) -> None:
    await onboard(client, "a@example.co.za")
    pid = (await client.post(URL, json={"name": "Secret", "unit_price": "1"})).json()["id"]
    await onboard(client, "b@example.co.za")
    assert (await client.get(URL, params={"status": "all"})).json()["total"] == 0
    assert (await client.get(f"{URL}/{pid}")).status_code == 404
    assert (await client.patch(f"{URL}/{pid}", json={"unit_price": "0"})).status_code == 404
