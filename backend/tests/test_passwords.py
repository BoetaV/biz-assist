"""Forgot / reset / change password."""

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.integrations import email
from app.models import PasswordReset
from app.services import passwords
from tests.conftest import onboard

EMAIL, PW = "thandi@example.co.za", "s3cure-pass"
A = "/api/v1/auth"


@pytest.fixture
def outbox(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    sent: list[dict[str, Any]] = []

    async def fake_send(**kw: Any) -> bool:
        sent.append(kw)
        return True

    monkeypatch.setattr(email, "send_email", fake_send)
    return sent


def _token(mail: dict[str, Any]) -> str:
    return str(mail["text"].split("token=", 1)[1].split()[0])


async def test_forgot_and_reset(client: httpx.AsyncClient, outbox: list[dict[str, Any]]) -> None:
    await onboard(client, EMAIL)
    old_cookies = dict(client.cookies)
    client.cookies.clear()

    # Same answer for an account and for a stranger.
    r1 = await client.post(f"{A}/forgot-password", json={"email": "THANDI@example.co.za"})
    r2 = await client.post(f"{A}/forgot-password", json={"email": "nobody@example.co.za"})
    assert r1.status_code == r2.status_code == 202 and r1.json() == r2.json()
    assert len(outbox) == 1 and outbox[0]["to"] == EMAIL
    assert "reset-password?token=" in outbox[0]["html"]
    token = _token(outbox[0])

    # Too short is refused before the link is spent.
    r = await client.post(f"{A}/reset-password", json={"token": token, "password": "short"})
    assert r.status_code == 422
    r = await client.post(
        f"{A}/reset-password", json={"token": token, "password": "brand-new-pass"}
    )
    assert r.status_code == 200, r.text
    assert (await client.get(f"{A}/me")).status_code == 200  # signed straight in

    # The link works once; the new password works, the old one doesn't.
    r = await client.post(f"{A}/reset-password", json={"token": token, "password": "another-pass"})
    assert r.status_code == 400
    client.cookies.clear()
    assert (
        await client.post(f"{A}/login", json={"email": EMAIL, "password": PW})
    ).status_code == 401
    ok = await client.post(f"{A}/login", json={"email": EMAIL, "password": "brand-new-pass"})
    assert ok.status_code == 200

    # The session from before the reset is signed out (access and refresh).
    client.cookies.clear()
    client.cookies.update(old_cookies)
    assert (await client.get(f"{A}/me")).status_code == 401
    assert (await client.post(f"{A}/refresh")).status_code == 401


async def test_expired_links_and_rate_limit(
    client: httpx.AsyncClient,
    outbox: list[dict[str, Any]],
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await onboard(client, EMAIL)
    client.cookies.clear()
    for _ in range(passwords.MAX_PER_HOUR + 2):
        await client.post(f"{A}/forgot-password", json={"email": EMAIL})
    assert len(outbox) == passwords.MAX_PER_HOUR  # no flood of emails

    async with session_factory() as s:
        for row in (await s.execute(select(PasswordReset))).scalars():
            row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        await s.commit()
    r = await client.post(
        f"{A}/reset-password", json={"token": _token(outbox[0]), "password": "brand-new-pass"}
    )
    assert r.status_code == 400 and "expired" in r.json()["detail"]


async def test_change_password(client: httpx.AsyncClient) -> None:
    await onboard(client, EMAIL)
    bad = await client.post(
        f"{A}/change-password", json={"current_password": "wrong", "new_password": "brand-new-pass"}
    )
    assert bad.status_code == 400
    same = await client.post(
        f"{A}/change-password", json={"current_password": PW, "new_password": PW}
    )
    assert same.status_code == 422
    r = await client.post(
        f"{A}/change-password", json={"current_password": PW, "new_password": "brand-new-pass"}
    )
    assert r.status_code == 204
    # This device stays signed in.
    assert (await client.get(f"{A}/me")).status_code == 200
    client.cookies.clear()
    ok = await client.post(f"{A}/login", json={"email": EMAIL, "password": "brand-new-pass"})
    assert ok.status_code == 200


async def test_without_email_service_nothing_breaks(client: httpx.AsyncClient) -> None:
    """No RESEND_API_KEY: the request still succeeds (development logs the link instead)."""
    await onboard(client, EMAIL)
    r = await client.post(f"{A}/forgot-password", json={"email": EMAIL})
    assert r.status_code == 202
