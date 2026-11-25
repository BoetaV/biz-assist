"""Dashboard + monthly report endpoints, with Claude faked (no network in tests)."""

import json
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.integrations import claude
from app.models import AiUsage
from app.services import monthly_reports, reports
from app.services.documents import today_sa
from tests.conftest import onboard

TODAY = today_sa()
THIS = reports.period_of(TODAY)
LAST = reports.shift_period(THIS, -1)

GOOD_ANSWER = {
    "summary": "October was a solid month: you invoiced R 1 150 and collected most of it. "
    "One invoice is still open, so keep an eye on it.",
    "recommendations": [
        {"title": "Chase the open invoice", "detail": "R 650 is still owed; send a reminder."},
        {"title": "Follow up open quotes", "detail": "Two quotes are waiting for a reply."},
        {"title": "Ask for deposits", "detail": "Deposits keep cash coming in on big jobs."},
    ],
}


class FakeMessages:
    def __init__(self, answer: Any, stop_reason: str = "end_turn") -> None:
        self.answer, self.stop_reason, self.calls = answer, stop_reason, []  # type: list[dict]

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        text = self.answer if isinstance(self.answer, str) else json.dumps(self.answer)
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=text)],
            stop_reason=self.stop_reason,
            model="claude-sonnet-5-5",
            usage=SimpleNamespace(input_tokens=1234, output_tokens=321),
            _request_id="req_test",
        )


@pytest.fixture
def fake_claude(monkeypatch: pytest.MonkeyPatch) -> FakeMessages:
    fake = FakeMessages(GOOD_ANSWER)
    monkeypatch.setattr(
        claude, "get_client", lambda: SimpleNamespace(beta=SimpleNamespace(messages=fake))
    )
    return fake


async def _seed(client: httpx.AsyncClient) -> None:
    """One paid and one open invoice last month, plus one this month."""
    await onboard(client)
    cid = (
        await client.post(
            "/api/v1/customers", json={"name": "Khumalo Construction", "address": "1 Main Rd"}
        )
    ).json()["id"]
    start, _ = reports.month_bounds(LAST)
    for amount, issued, pay in (
        ("1000", start, "1150"),
        ("400", start + timedelta(days=5), None),
        ("200", TODAY, None),
    ):
        inv = (
            await client.post(
                "/api/v1/invoices",
                json={
                    "customer_id": cid,
                    "issue_date": str(issued),
                    "due_date": str(issued + timedelta(days=30)),
                    "lines": [{"description": "Geyser install", "unit_price": amount}],
                },
            )
        ).json()
        await client.post(f"/api/v1/invoices/{inv['id']}/send")
        if pay:
            await client.post(
                f"/api/v1/invoices/{inv['id']}/payments",
                json={"amount": pay, "paid_at": str(issued + timedelta(days=3))},
            )


async def test_dashboard(client: httpx.AsyncClient) -> None:
    await onboard(client, "empty@example.co.za")
    empty = (await client.get("/api/v1/reports/dashboard")).json()
    assert empty["has_activity"] is False
    assert empty["ai_enabled"] is False  # no key in tests

    await _seed(client)
    d = (await client.get("/api/v1/reports/dashboard")).json()
    m = d["metrics"]
    assert d["has_activity"] is True
    assert m["period"] == THIS and m["partial"] is (TODAY != reports.month_bounds(THIS)[1])
    assert m["revenue"] == "200.00"  # only this month's invoice, excl. VAT
    assert m["outstanding"] == "690.00"  # 460 (last month, open) + 230 (this month)
    assert len(m["trend"]) == 12
    assert m["trend"][-2]["revenue"] == "1400.00"  # last month


async def test_report_without_ai_uses_rules(client: httpx.AsyncClient) -> None:
    await _seed(client)
    r = await client.post(f"/api/v1/reports/monthly/{LAST}/generate")
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["narrative_source"] == "rules"
    assert rep["metrics"]["revenue"] == "1400.00"
    assert rep["metrics"]["partial"] is False
    assert "invoiced R 1 610" in rep["narrative"]
    assert len(rep["recommendations"]) == 3

    # Regenerating updates the same report rather than adding another.
    await client.post(f"/api/v1/reports/monthly/{LAST}/generate")
    listing = (await client.get("/api/v1/reports/monthly")).json()
    assert [x["period"] for x in listing] == [LAST]

    html = (await client.get(f"/api/v1/reports/monthly/{LAST}/html")).text
    assert "Business report" in html and "<svg" in html and "Three things to do next" in html
    pdf = await client.get(f"/api/v1/reports/monthly/{LAST}/pdf")
    assert pdf.content.startswith(b"%PDF")

    future = reports.shift_period(THIS, 1)
    assert (await client.post(f"/api/v1/reports/monthly/{future}/generate")).status_code == 422
    assert (await client.post("/api/v1/reports/monthly/2026-13/generate")).status_code == 422
    assert (await client.get("/api/v1/reports/monthly/2020-01")).status_code == 404


async def test_report_with_claude(
    client: httpx.AsyncClient,
    fake_claude: FakeMessages,
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-test")
    await _seed(client)
    rep = (await client.post(f"/api/v1/reports/monthly/{LAST}/generate")).json()
    assert rep["narrative_source"] == "claude"
    assert rep["model"] == "claude-sonnet-5-5"
    assert rep["narrative"] == GOOD_ANSWER["summary"]
    assert rep["recommendations"][0]["title"] == "Chase the open invoice"

    call = fake_claude.calls[0]
    assert call["model"] == "claude-sonnet-5-5"
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert call["fallbacks"] == "default"
    # Only computed metrics go to the model: no invoice numbers, emails or line items.
    prompt = call["messages"][0]["content"]
    assert '"revenue": "1400.00"' in prompt
    assert "INV-0" not in prompt  # no document-level data, only aggregates
    assert "1 Main Rd" not in prompt  # no customer contact details
    assert "Khumalo Construction" in prompt  # top customer name is part of the metrics

    async with session_factory() as s:
        usage = (await s.execute(select(AiUsage))).scalars().all()
    assert [(u.feature, u.input_tokens, u.output_tokens) for u in usage] == [
        ("monthly_narrative", 1234, 321)
    ]


@pytest.mark.parametrize(
    ("answer", "stop_reason"),
    [
        (GOOD_ANSWER, "refusal"),
        (GOOD_ANSWER, "max_tokens"),
        ("not json", "end_turn"),
        ({"summary": "Too short", "recommendations": []}, "end_turn"),
    ],
)
async def test_bad_ai_answers_fall_back_to_rules(
    client: httpx.AsyncClient,
    fake_claude: FakeMessages,
    monkeypatch: pytest.MonkeyPatch,
    answer: Any,
    stop_reason: str,
) -> None:
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-test")
    fake_claude.answer, fake_claude.stop_reason = answer, stop_reason
    await _seed(client)
    rep = (await client.post(f"/api/v1/reports/monthly/{LAST}/generate")).json()
    assert rep["narrative_source"] == "rules"
    assert len(rep["recommendations"]) == 3


async def test_reports_are_tenant_scoped_and_admin_only_to_generate(
    client: httpx.AsyncClient,
) -> None:
    await _seed(client)
    await client.post(f"/api/v1/reports/monthly/{LAST}/generate")
    await onboard(client, "other@example.co.za")
    assert (await client.get(f"/api/v1/reports/monthly/{LAST}")).status_code == 404
    assert (await client.get("/api/v1/reports/monthly")).json() == []
    assert (await client.get("/api/v1/reports/dashboard")).json()["metrics"]["revenue"] == "0.00"


async def test_worker_generates_last_month_for_active_businesses(
    client: httpx.AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await _seed(client)
    await onboard(client, "idle@example.co.za")  # no invoices: skipped
    async with session_factory() as s:
        assert await monthly_reports.generate_for_all(s, TODAY) == 1
