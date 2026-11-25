"""Team members and invitations (milestone 10)."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Business, Invitation
from tests.conftest import onboard, register

SF = async_sessionmaker[AsyncSession]
OWNER, SIPHO, LERATO = "thandi@example.co.za", "sipho@example.co.za", "lerato@example.co.za"


async def _login(client: httpx.AsyncClient, email: str) -> None:
    client.cookies.clear()
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": "s3cure-pass"})
    assert r.status_code == 200, r.text


async def _invite(client: httpx.AsyncClient, email: str, role: str = "staff") -> dict[str, Any]:
    r = await client.post("/api/v1/team/invites", json={"email": email, "role": role})
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def _token(url: str) -> str:
    return url.rsplit("/invite/", 1)[1]


async def _join(client: httpx.AsyncClient, email: str, url: str) -> httpx.Response:
    client.cookies.clear()
    await register(client, email=email)  # signs them in (or fails if they exist: then log in)
    if (await client.get("/api/v1/auth/me")).status_code != 200:
        await _login(client, email)
    return await client.post(f"/api/v1/invites/{_token(url)}/accept")


async def test_invite_accept_and_work_in_the_business(client: httpx.AsyncClient) -> None:
    biz = await onboard(client, OWNER)
    inv = await _invite(client, SIPHO.upper())  # stored lower-case
    assert inv["email"] == SIPHO and inv["url"].startswith("http://localhost:3000/invite/")

    # Anyone can see what the link is for (no sign-in needed).
    client.cookies.clear()
    info = (await client.get(f"/api/v1/invites/{_token(inv['url'])}")).json()
    assert info == {
        "business_name": f"Biz of {OWNER}",
        "invited_by": "Thandi",
        "email": SIPHO,
        "role": "staff",
        "state": "valid",
    }

    r = await _join(client, SIPHO, inv["url"])
    assert r.status_code == 200, r.text
    assert r.json()["business_id"] == biz["id"]
    # Sipho now works in Thandi's business (the business header picks it).
    h = {"X-Business-Id": biz["id"]}
    assert (await client.get("/api/v1/business", headers=h)).json()["role"] == "staff"
    r = await client.post("/api/v1/customers", json={"name": "Dlamini"}, headers=h)
    assert r.status_code == 201
    # The link is single use.
    assert (await client.post(f"/api/v1/invites/{_token(inv['url'])}/accept")).status_code == 410

    await _login(client, OWNER)
    team = (await client.get("/api/v1/team")).json()
    assert [(m["email"], m["role"], m["is_you"]) for m in team["members"]] == [
        (OWNER, "owner", True),
        (SIPHO, "staff", False),
    ]
    assert team["invites"] == [] and team["seats_used"] == 2


async def test_only_the_invited_email_can_accept(client: httpx.AsyncClient) -> None:
    await onboard(client, OWNER)
    inv = await _invite(client, SIPHO)
    r = await _join(client, LERATO, inv["url"])
    assert r.status_code == 403 and SIPHO in r.json()["detail"]


async def test_expired_and_revoked_links(client: httpx.AsyncClient, session_factory: SF) -> None:
    await onboard(client, OWNER)
    a = await _invite(client, SIPHO)
    b = await _invite(client, LERATO)
    async with session_factory() as s:
        inv = await s.get(Invitation, uuid.UUID(a["id"]))
        assert inv is not None
        inv.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        await s.commit()
    assert (await client.delete(f"/api/v1/team/invites/{b['id']}")).status_code == 204

    assert (await client.get(f"/api/v1/invites/{_token(a['url'])}")).json()["state"] == "expired"
    assert (await client.get(f"/api/v1/invites/{_token(b['url'])}")).json()["state"] == "revoked"

    # A new link brings an expired invitation back; the old link stays dead.
    fresh = (await client.post(f"/api/v1/team/invites/{a['id']}/link")).json()
    assert (await client.get(f"/api/v1/invites/{_token(fresh['url'])}")).json()["state"] == "valid"
    assert (await client.get(f"/api/v1/invites/{_token(a['url'])}")).status_code == 404
    assert (await _join(client, SIPHO, fresh["url"])).status_code == 200


async def test_seats_follow_the_plan(client: httpx.AsyncClient, session_factory: SF) -> None:
    biz = await onboard(client, OWNER)
    # Free plan: just the owner.
    async with session_factory() as s:
        b = await s.get(Business, uuid.UUID(biz["id"]))
        assert b is not None
        b.trial_ends_at = datetime.now(UTC) - timedelta(days=1)
        await s.commit()
    r = await client.post("/api/v1/team/invites", json={"email": SIPHO, "role": "staff"})
    assert r.status_code == 402 and r.json()["quota"] == "seats"

    # Starter: 3 people, and pending invitations hold a seat.
    async with session_factory() as s:
        b = await s.get(Business, uuid.UUID(biz["id"]))
        assert b is not None
        b.plan, b.plan_status = "starter", "active"
        b.plan_renews_at = datetime.now(UTC) + timedelta(days=20)
        await s.commit()
    await _invite(client, SIPHO)
    await _invite(client, LERATO)
    r = await client.post("/api/v1/team/invites", json={"email": "x@example.co.za"})
    assert r.status_code == 402
    # Re-inviting the same person replaces their link instead of taking another seat.
    await _invite(client, SIPHO)
    assert (await client.get("/api/v1/team")).json()["seats_used"] == 3


async def test_roles_and_removal_rules(client: httpx.AsyncClient) -> None:
    biz = await onboard(client, OWNER)
    h = {"X-Business-Id": biz["id"]}
    admin = await _invite(client, SIPHO, "admin")
    staff = await _invite(client, LERATO, "staff")
    await _join(client, SIPHO, admin["url"])
    await _join(client, LERATO, staff["url"])

    # Staff can't invite or remove anyone.
    r = await client.post("/api/v1/team/invites", json={"email": "a@b.co.za"}, headers=h)
    assert r.status_code == 403
    team = (await client.get("/api/v1/team", headers=h)).json()
    ids = {m["email"]: m["user_id"] for m in team["members"]}
    assert (await client.delete(f"/api/v1/team/members/{ids[SIPHO]}", headers=h)).status_code == 403

    # Admins invite staff only, can't change roles, and can't remove the owner or other admins.
    await _login(client, SIPHO)
    r = await client.post(
        "/api/v1/team/invites", json={"email": "a@b.co.za", "role": "admin"}, headers=h
    )
    assert r.status_code == 403
    r = await client.patch(f"/api/v1/team/members/{ids[LERATO]}", json={"role": "admin"}, headers=h)
    assert r.status_code == 403
    assert (await client.delete(f"/api/v1/team/members/{ids[OWNER]}", headers=h)).status_code == 403
    assert (
        await client.delete(f"/api/v1/team/members/{ids[LERATO]}", headers=h)
    ).status_code == 204

    # The owner changes roles; nobody can make a second owner or remove themselves.
    await _login(client, OWNER)
    r = await client.patch(f"/api/v1/team/members/{ids[SIPHO]}", json={"role": "staff"})
    assert r.status_code == 204
    r = await client.patch(f"/api/v1/team/members/{ids[SIPHO]}", json={"role": "owner"})
    assert r.status_code == 422
    assert (await client.delete(f"/api/v1/team/members/{ids[OWNER]}")).status_code == 422
    assert (await client.delete(f"/api/v1/team/members/{ids[SIPHO]}")).status_code == 204

    # A removed member loses access straight away.
    await _login(client, SIPHO)
    assert (await client.get("/api/v1/business", headers=h)).status_code == 403
