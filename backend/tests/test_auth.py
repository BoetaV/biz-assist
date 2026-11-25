import httpx

from tests.conftest import register


async def test_register_sets_cookies_and_me_works(client: httpx.AsyncClient) -> None:
    r = await register(client, email="Thandi@Example.co.za")
    assert r.status_code == 201
    assert r.json()["email"] == "thandi@example.co.za"
    assert "password_hash" not in r.json()
    assert {"ba_access", "ba_refresh", "ba_session"} <= set(client.cookies.keys())

    me = await client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["name"] == "Thandi"
    assert me.json()["businesses"] == []


async def test_duplicate_email_rejected(client: httpx.AsyncClient) -> None:
    await register(client)
    client.cookies.clear()
    r = await register(client, email="THANDI@example.co.za")
    assert r.status_code == 409


async def test_short_password_rejected(client: httpx.AsyncClient) -> None:
    r = await register(client, password="short")
    assert r.status_code == 422


async def test_login(client: httpx.AsyncClient) -> None:
    await register(client)
    client.cookies.clear()

    bad = await client.post(
        "/api/v1/auth/login", json={"email": "thandi@example.co.za", "password": "nope-nope"}
    )
    assert bad.status_code == 401
    unknown = await client.post(
        "/api/v1/auth/login", json={"email": "nobody@example.co.za", "password": "s3cure-pass"}
    )
    assert unknown.status_code == 401
    assert unknown.json() == bad.json()

    ok = await client.post(
        "/api/v1/auth/login", json={"email": "thandi@example.co.za", "password": "s3cure-pass"}
    )
    assert ok.status_code == 200
    assert (await client.get("/api/v1/auth/me")).status_code == 200


async def test_me_requires_auth(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_refresh_and_logout(client: httpx.AsyncClient) -> None:
    await register(client)
    old_access = client.cookies.get("ba_access")
    client.cookies.delete("ba_access")

    r = await client.post("/api/v1/auth/refresh")
    assert r.status_code == 204
    assert client.cookies.get("ba_access") not in (None, old_access)
    assert (await client.get("/api/v1/auth/me")).status_code == 200

    r = await client.post("/api/v1/auth/logout")
    assert r.status_code == 204
    assert "ba_access" not in client.cookies
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401


async def test_access_token_in_refresh_cookie_rejected(client: httpx.AsyncClient) -> None:
    await register(client)
    access = client.cookies.get("ba_access")
    client.cookies.clear()
    client.cookies.set("ba_refresh", access or "", domain="test.local", path="/api/v1/auth")
    client.cookies.set("ba_session", "1", domain="test.local", path="/")
    r = await client.post("/api/v1/auth/refresh")
    assert r.status_code == 401
    # A failed refresh must clear the session hint, or the frontend middleware keeps the
    # user on app pages while every API call fails.
    assert "ba_session" not in client.cookies
