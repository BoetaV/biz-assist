import httpx

from tests.conftest import BUSINESS, register

PNG_1PX = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
    b"\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00"
    b"\x00\x00\x00IEND\xaeB`\x82"
)


async def test_onboarding_required_before_business_exists(client: httpx.AsyncClient) -> None:
    await register(client)
    r = await client.get("/api/v1/business")
    assert r.status_code == 409
    assert r.json()["detail"] == "onboarding_required"


async def test_create_and_read_business(client: httpx.AsyncClient) -> None:
    await register(client)
    r = await client.post("/api/v1/businesses", json=BUSINESS)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["role"] == "owner"
    assert body["currency"] == "ZAR"
    assert body["invoice_prefix"] == "INV"
    assert body["payment_terms_days"] == 30
    assert body["bank_details"]["branch_code"] == "250655"

    current = await client.get("/api/v1/business")
    assert current.status_code == 200
    assert current.json()["id"] == body["id"]

    me = await client.get("/api/v1/auth/me")
    assert [b["name"] for b in me.json()["businesses"]] == [BUSINESS["name"]]


async def test_vat_rules(client: httpx.AsyncClient) -> None:
    await register(client)
    missing = {**BUSINESS, "vat_no": None}
    assert (await client.post("/api/v1/businesses", json=missing)).status_code == 422
    bad = {**BUSINESS, "vat_no": "123"}
    assert (await client.post("/api/v1/businesses", json=bad)).status_code == 422
    not_registered = {**BUSINESS, "vat_registered": False, "vat_no": None}
    assert (await client.post("/api/v1/businesses", json=not_registered)).status_code == 201

    # Turning VAT on without a number is refused on update too.
    r = await client.patch("/api/v1/business", json={"vat_registered": True})
    assert r.status_code == 422


async def test_update_business(client: httpx.AsyncClient) -> None:
    await register(client)
    await client.post("/api/v1/businesses", json=BUSINESS)
    r = await client.patch(
        "/api/v1/business",
        json={"trading_name": "Mokoena Plumbing", "payment_terms_days": 14, "name": None},
    )
    assert r.status_code == 200, r.text
    assert r.json()["trading_name"] == "Mokoena Plumbing"
    assert r.json()["payment_terms_days"] == 14
    assert r.json()["name"] == BUSINESS["name"]  # null ignored for required field

    assert (await client.patch("/api/v1/business", json={"brand_color": "blue"})).status_code == 422


async def test_tenant_isolation(client: httpx.AsyncClient) -> None:
    await register(client, email="a@example.co.za")
    a_business = (await client.post("/api/v1/businesses", json=BUSINESS)).json()

    client.cookies.clear()
    await register(client, email="b@example.co.za")
    await client.post("/api/v1/businesses", json={"name": "B Traders"})

    headers = {"X-Business-Id": a_business["id"]}
    assert (await client.get("/api/v1/business", headers=headers)).status_code == 403
    r = await client.patch("/api/v1/business", headers=headers, json={"name": "Hijacked"})
    assert r.status_code == 403

    own = await client.get("/api/v1/business")
    assert own.json()["name"] == "B Traders"


async def test_logo_upload(client: httpx.AsyncClient) -> None:
    await register(client)
    await client.post("/api/v1/businesses", json=BUSINESS)

    r = await client.post(
        "/api/v1/business/logo", files={"file": ("logo.png", PNG_1PX, "image/png")}
    )
    assert r.status_code == 200, r.text
    assert r.json()["logo_url"].startswith("/media/logos/")
    assert r.json()["logo_url"].endswith(".png")

    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    r = await client.post("/api/v1/business/logo", files={"file": ("x.png", svg, "image/png")})
    assert r.status_code == 415

    big = b"\x89PNG\r\n\x1a\n" + b"0" * (2 * 1024 * 1024)
    r = await client.post("/api/v1/business/logo", files={"file": ("big.png", big, "image/png")})
    assert r.status_code == 413
