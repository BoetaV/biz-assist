import httpx

from tests.conftest import onboard

URL = "/api/v1/customers"

KHUMALO = {
    "name": "Khumalo Construction",
    "contact_person": "Sipho Khumalo",
    "email": "Sipho@Khumalo.co.za",
    "phone_whatsapp": "082 123 4567",
    "vat_no": "4987654321",
    "tags": ["VIP", "Construction", "vip"],
    "credit_limit": "R 50 000,00",
}


async def test_create_normalises_input(client: httpx.AsyncClient) -> None:
    await onboard(client)
    r = await client.post(URL, json=KHUMALO)
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["email"] == "sipho@khumalo.co.za"
    assert c["phone_whatsapp"] == "+27821234567"
    assert c["tags"] == ["VIP", "Construction"]  # de-duplicated, case-insensitive
    assert c["credit_limit"] == "50000.00"  # money is a string, never a float
    assert c["whatsapp_opt_in"] is False
    assert c["whatsapp_opt_in_at"] is None


async def test_validation(client: httpx.AsyncClient) -> None:
    await onboard(client)
    assert (await client.post(URL, json={"name": "  "})).status_code == 422
    assert (await client.post(URL, json={"name": "X", "phone_whatsapp": "123"})).status_code == 422
    assert (await client.post(URL, json={"name": "X", "vat_no": "123"})).status_code == 422
    assert (await client.post(URL, json={"name": "X", "credit_limit": "-5"})).status_code == 422
    # Blank optional strings from forms become null, not validation errors.
    r = await client.post(URL, json={"name": "X", "email": "", "phone_whatsapp": "", "vat_no": ""})
    assert r.status_code == 201, r.text
    assert r.json()["email"] is None


async def test_list_search_and_tags(client: httpx.AsyncClient) -> None:
    await onboard(client)
    await client.post(URL, json=KHUMALO)
    await client.post(URL, json={"name": "Cape Fresh Foods", "tags": ["Retail"]})
    await client.post(URL, json={"name": "Botha Auto 100%", "email": "info@botha.co.za"})

    page = (await client.get(URL)).json()
    assert page["total"] == 3
    assert [c["name"] for c in page["items"]] == [
        "Botha Auto 100%",
        "Cape Fresh Foods",
        "Khumalo Construction",
    ]

    names = lambda r: [c["name"] for c in r.json()["items"]]  # noqa: E731
    assert names(await client.get(URL, params={"q": "fresh"})) == ["Cape Fresh Foods"]
    assert names(await client.get(URL, params={"q": "sipho"})) == ["Khumalo Construction"]
    assert names(await client.get(URL, params={"q": "082 123"})) == ["Khumalo Construction"]
    assert names(await client.get(URL, params={"q": "100%"})) == ["Botha Auto 100%"]
    assert names(await client.get(URL, params={"q": "%"})) == ["Botha Auto 100%"]  # escaped
    assert names(await client.get(URL, params={"tag": "vip"})) == ["Khumalo Construction"]

    r = await client.get(URL, params={"limit": 2, "offset": 2})
    assert r.json()["total"] == 3
    assert names(r) == ["Khumalo Construction"]

    assert (await client.get(f"{URL}/tags")).json() == ["Construction", "Retail", "VIP"]


async def test_update_and_opt_in(client: httpx.AsyncClient) -> None:
    await onboard(client)
    cid = (await client.post(URL, json=KHUMALO)).json()["id"]

    r = await client.patch(f"{URL}/{cid}", json={"whatsapp_opt_in": True, "notes": "Pays on 25th"})
    assert r.status_code == 200
    assert r.json()["whatsapp_opt_in"] is True
    assert r.json()["whatsapp_opt_in_at"] is not None
    assert r.json()["notes"] == "Pays on 25th"

    r = await client.patch(
        f"{URL}/{cid}", json={"whatsapp_opt_in": False, "name": None, "tags": None}
    )
    assert r.json()["whatsapp_opt_in_at"] is None
    assert r.json()["name"] == "Khumalo Construction"  # null ignored for required field
    assert r.json()["tags"] == []


async def test_tenant_isolation(client: httpx.AsyncClient) -> None:
    await onboard(client, "a@example.co.za")
    cid = (await client.post(URL, json=KHUMALO)).json()["id"]

    await onboard(client, "b@example.co.za")
    assert (await client.get(URL)).json()["total"] == 0
    assert (await client.get(f"{URL}/{cid}")).status_code == 404
    assert (await client.patch(f"{URL}/{cid}", json={"name": "Mine now"})).status_code == 404
    assert (await client.delete(f"{URL}/{cid}")).status_code == 404
    assert (await client.get(f"{URL}/{cid}/export")).status_code == 404
    assert (await client.get(f"{URL}/tags")).json() == []


async def test_popia_export_and_delete(client: httpx.AsyncClient) -> None:
    await onboard(client)
    cid = (await client.post(URL, json=KHUMALO)).json()["id"]

    export = await client.get(f"{URL}/{cid}/export")
    assert export.status_code == 200
    assert export.json()["customer"]["email"] == "sipho@khumalo.co.za"

    assert (await client.delete(f"{URL}/{cid}")).status_code == 204
    assert (await client.get(f"{URL}/{cid}")).status_code == 404
