"""Gap-free numbering under concurrency. Needs real Postgres row locks, so it only runs when
TEST_POSTGRES_URL points at a disposable database, e.g.

    TEST_POSTGRES_URL=postgresql+asyncpg://bizassist:bizassist@localhost:55432/bizassist_test
"""

import asyncio
import os
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from app.models import Base, Business, DocumentKind
from app.services.numbering import next_number

PG_URL = os.environ.get("TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not PG_URL, reason="TEST_POSTGRES_URL not set")


async def _warm_pool(engine: AsyncEngine, n: int) -> None:
    """Open the pool's connections one at a time before the race.

    The test is about row-lock contention, not connection storms: Docker Desktop's port
    forwarding on Windows resets some of 25 simultaneous new TCP connections (WinError 64).
    """
    conns = [await engine.connect() for _ in range(n)]
    for c in conns:
        await c.close()


async def test_concurrent_issues_get_unique_consecutive_numbers() -> None:
    assert PG_URL
    engine = create_async_engine(PG_URL, pool_size=10, max_overflow=0)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as s:
        biz = Business(
            id=uuid.uuid4(),
            name="Race Ltd",
            invoice_prefix="INV",
            quote_prefix="QUO",
            vat_registered=False,
            brand_color="#000000",
            payment_terms_days=30,
            currency="ZAR",
        )
        s.add(biz)
        await s.commit()

    async def issue(fail: bool = False) -> str | None:
        async with factory() as s:
            b = await s.get(Business, biz.id)
            assert b
            number = await next_number(s, b, DocumentKind.invoice)
            await asyncio.sleep(0.01)  # hold the lock a moment to force contention
            if fail:
                await s.rollback()  # e.g. validation failed after numbering
                return None
            await s.commit()
            return number

    await _warm_pool(engine, 10)
    # 25 concurrent issues over 10 connections (tasks queue for the pool and then for the
    # row lock); 5 of them roll back, and those must not leave gaps.
    results = await asyncio.gather(*(issue(fail=i % 5 == 0) for i in range(25)))
    numbers = sorted(n for n in results if n)
    assert numbers == [f"INV-{i:06d}" for i in range(1, 21)]

    async with factory() as s:
        value = (await s.execute(text("SELECT next_value FROM document_sequences"))).scalar_one()
        assert value == 21
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


async def test_first_ever_issue_race_creates_one_sequence_row() -> None:
    assert PG_URL
    engine = create_async_engine(PG_URL, pool_size=10, max_overflow=0)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        biz = Business(
            id=uuid.uuid4(),
            name="Race Ltd",
            invoice_prefix="INV",
            quote_prefix="QUO",
            vat_registered=False,
            brand_color="#000000",
            payment_terms_days=30,
            currency="ZAR",
        )
        s.add(biz)
        await s.commit()

    async def issue() -> str:
        async with factory() as s:
            b = await s.get(Business, biz.id)
            assert b
            n = await next_number(s, b, DocumentKind.quote)
            await s.commit()
            return n

    await _warm_pool(engine, 8)
    numbers = sorted(await asyncio.gather(*(issue() for _ in range(8))))
    assert numbers == [f"QUO-{i:06d}" for i in range(1, 9)]
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()
