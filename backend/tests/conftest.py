import os
import tempfile
from collections.abc import AsyncIterator

os.environ.setdefault("JWT_SECRET", "test-secret-that-is-long-enough-for-hs256-signing")
os.environ["ENVIRONMENT"] = "test"
os.environ["MEDIA_DIR"] = tempfile.mkdtemp(prefix="bizassist-media-")
for key in ("R2_BUCKET", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"):
    os.environ[key] = ""

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.db import get_session
from app.main import create_app
from app.models import Base


@pytest.fixture
async def session_factory() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(
        "sqlite+aiosqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
async def client(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()

    async def _session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_session] = _session
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test.local") as c:
        yield c


async def register(
    client: httpx.AsyncClient, email: str = "thandi@example.co.za", password: str = "s3cure-pass"
) -> httpx.Response:
    return await client.post(
        "/api/v1/auth/register", json={"email": email, "password": password, "name": "Thandi"}
    )


BUSINESS = {
    "name": "Mokoena Plumbing (Pty) Ltd",
    "vat_registered": True,
    "vat_no": "4123456789",
    "address": "12 Long Street\nCape Town\n8001",
    "bank_details": {
        "bank_name": "FNB",
        "account_holder": "Mokoena Plumbing",
        "account_number": "62812345678",
        "branch_code": "250655",
    },
}


async def onboard(client: httpx.AsyncClient, email: str = "thandi@example.co.za") -> dict[str, str]:
    """Register a fresh user with a business; the client is left signed in as them."""
    client.cookies.clear()
    await register(client, email=email)
    r = await client.post("/api/v1/businesses", json={**BUSINESS, "name": f"Biz of {email}"})
    assert r.status_code == 201, r.text
    business: dict[str, str] = r.json()
    return business
