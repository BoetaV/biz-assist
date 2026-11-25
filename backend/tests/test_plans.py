"""Pricing plans: trial, limits, and PayFast subscription billing (milestone 9)."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.integrations import payfast
from app.models import AiUsage, Business
from app.services import billing, plans
from app.services.plans import PLANS, PlanId
from tests.conftest import onboard

SF = async_sessionmaker[AsyncSession]
MERCHANT = {"id": "10000100", "key": "46f0cd694581a", "passphrase": "jt7NOE43FZPn"}


def _business(**kw: Any) -> Business:
    return Business(name="Test", **kw)


NOW = datetime(2026, 11, 25, 10, 0, tzinfo=UTC)


# --- pure rules -----------------------------------------------------------------------


def test_new_business_is_on_a_pro_trial_then_free() -> None:
    b = _business(plan="free", trial_ends_at=NOW + timedelta(days=14))
    assert plans.plan_state(b, NOW) == (PLANS[PlanId.pro], "trial")
    assert plans.plan_state(b, NOW + timedelta(days=15)) == (PLANS[PlanId.free], "free")


def test_paid_plan_runs_to_renewal_plus_grace() -> None:
    renews = NOW + timedelta(days=10)
    b = _business(plan="starter", plan_status="active", plan_renews_at=renews)
    assert plans.plan_state(b, NOW) == (PLANS[PlanId.starter], "active")
    assert plans.plan_state(b, renews + timedelta(days=1))[1] == "past_due"
    assert plans.plan_state(b, renews + timedelta(days=4))[1] == "free"
    b.plan_status = "cancelled"
    assert plans.plan_state(b, NOW) == (PLANS[PlanId.starter], "cancelled")


def test_paid_plan_beats_trial() -> None:
    b = _business(
        plan="starter",
        plan_status="active",
        plan_renews_at=NOW + timedelta(days=30),
        trial_ends_at=NOW + timedelta(days=5),
    )
    assert plans.effective_plan(b, NOW).id is PlanId.starter


def test_month_boundaries_are_johannesburg_time() -> None:
    # 30 Nov 23:30 UTC is already 1 Dec in Johannesburg (UTC+2).
    late = datetime(2026, 11, 30, 23, 30, tzinfo=UTC)
    assert plans.month_start(late) == datetime(2026, 11, 30, 22, 0, tzinfo=UTC)
    assert plans.next_month_start(NOW) == datetime(2026, 11, 30, 22, 0, tzinfo=UTC)
    assert plans.next_month_start(datetime(2026, 12, 5, tzinfo=UTC)) == datetime(
        2026, 12, 31, 22, 0, tzinfo=UTC
    )


def test_add_month_clamps_to_month_end() -> None:
    jan31 = datetime(2027, 1, 31, 10, 0, tzinfo=UTC)
    assert billing.add_month(jan31) == datetime(2027, 2, 28, 10, 0, tzinfo=UTC)
    assert billing.add_month(datetime(2026, 12, 15, tzinfo=UTC)).month == 1


# --- limits through the API -----------------------------------------------------------


async def _set(sf: SF, business_id: str, **values: Any) -> None:
    async with sf() as s:
        b = await s.get(Business, uuid.UUID(business_id))
        assert b is not None
        for k, v in values.items():
            setattr(b, k, v)
        await s.commit()


async def _end_trial(sf: SF, business_id: str) -> None:
    await _set(sf, business_id, trial_ends_at=datetime.now(UTC) - timedelta(days=1))


async def _draft_invoice(client: httpx.AsyncClient, customer_id: str) -> str:
    r = await client.post(
        "/api/v1/invoices",
        json={
            "customer_id": customer_id,
            "lines": [{"description": "Call-out", "qty": "1", "unit_price": "100.00"}],
        },
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


async def test_free_plan_caps_issued_documents(
    client: httpx.AsyncClient, session_factory: SF
) -> None:
    biz = await onboard(client)
    await _end_trial(session_factory, biz["id"])
    cid = (await client.post("/api/v1/customers", json={"name": "Dlamini", "address": "x"})).json()[
        "id"
    ]
    limit = PLANS[PlanId.free].documents
    assert limit is not None
    for _ in range(limit):
        assert (
            await client.post(f"/api/v1/invoices/{await _draft_invoice(client, cid)}/send")
        ).status_code == 200

    # Drafts are still free; issuing one more is not.
    draft = await _draft_invoice(client, cid)
    r = await client.post(f"/api/v1/invoices/{draft}/send")
    assert r.status_code == 402
    assert r.json()["code"] == "plan_limit" and r.json()["quota"] == "documents"
    # Nothing was numbered.
    assert (await client.get(f"/api/v1/invoices/{draft}")).json()["number"] is None

    billing_info = (await client.get("/api/v1/billing")).json()
    assert billing_info["state"] == "free"
    docs = next(u for u in billing_info["usage"] if u["quota"] == "documents")
    assert docs == {
        "quota": "documents",
        "label": "quotes and invoices",
        "used": limit,
        "limit": limit,
    }

    # Upgrading lifts the cap at once.
    await _set(
        session_factory,
        biz["id"],
        plan="starter",
        plan_status="active",
        plan_renews_at=datetime.now(UTC) + timedelta(days=20),
    )
    assert (await client.post(f"/api/v1/invoices/{draft}/send")).status_code == 200


async def test_ai_quota_counts_writer_calls_not_report_narratives(
    client: httpx.AsyncClient, session_factory: SF, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-test")
    biz = await onboard(client)
    await _end_trial(session_factory, biz["id"])
    async with session_factory() as s:
        bid = uuid.UUID(biz["id"])
        for _ in range(10):
            s.add(
                AiUsage(
                    business_id=bid,
                    feature="monthly_narrative",
                    model="m",
                    input_tokens=1,
                    output_tokens=1,
                )
            )
        for _ in range(PLANS[PlanId.free].ai or 0):
            s.add(
                AiUsage(
                    business_id=bid,
                    feature="writer.letter",
                    model="m",
                    input_tokens=1,
                    output_tokens=1,
                )
            )
        await s.commit()
    r = await client.post("/api/v1/ai/quote-from-text", json={"text": "paint 3 rooms"})
    assert r.status_code == 402 and r.json()["quota"] == "ai"


async def test_auto_reminders_need_a_paid_plan(
    client: httpx.AsyncClient, session_factory: SF
) -> None:
    biz = await onboard(client)
    # Allowed during the trial...
    assert (
        await client.patch("/api/v1/business", json={"wa_auto_reminders": True})
    ).status_code == 200
    await client.patch("/api/v1/business", json={"wa_auto_reminders": False})
    # ...but not on Free.
    await _end_trial(session_factory, biz["id"])
    r = await client.patch("/api/v1/business", json={"wa_auto_reminders": True})
    assert r.status_code == 402 and r.json()["quota"] == "auto_reminders"
    # Switching it off is always fine.
    assert (
        await client.patch("/api/v1/business", json={"wa_auto_reminders": False})
    ).status_code == 200


async def test_public_plan_list(client: httpx.AsyncClient) -> None:
    r = await client.get("/api/v1/plans")
    assert r.status_code == 200
    assert [p["id"] for p in r.json()] == ["free", "starter", "pro"]
    assert r.json()[1]["price"] == "149.00"


# --- subscriptions --------------------------------------------------------------------


@pytest.fixture
def billing_on(monkeypatch: pytest.MonkeyPatch) -> list[list[tuple[str, str]]]:
    s = get_settings()
    monkeypatch.setattr(s, "payfast_merchant_id", MERCHANT["id"])
    monkeypatch.setattr(s, "payfast_merchant_key", MERCHANT["key"])
    monkeypatch.setattr(s, "payfast_passphrase", MERCHANT["passphrase"])
    confirmed: list[list[tuple[str, str]]] = []

    async def confirm(pairs: list[tuple[str, str]], sandbox: bool) -> bool:
        assert sandbox  # never live outside production
        confirmed.append(pairs)
        return True

    monkeypatch.setattr(payfast, "confirm_with_payfast", confirm)
    return confirmed


def _itn(
    business_id: str,
    plan: str,
    *,
    status: str = "COMPLETE",
    amount: str = "149.00",
    pf_id: str = "2001",
    token: str = "tok-1",
    passphrase: str = MERCHANT["passphrase"],
) -> str:
    pairs = [
        ("m_payment_id", f"{business_id}:{plan}:abc"),
        ("pf_payment_id", pf_id),
        ("payment_status", status),
        ("item_name", "Biz-Assist plan"),
        ("amount_gross", amount),
        ("custom_str1", business_id),
        ("custom_str2", plan),
        ("token", token),
        ("merchant_id", MERCHANT["id"]),
    ]
    base = payfast.itn_param_string(pairs) + "&passphrase=" + passphrase
    pairs.append(("signature", hashlib.md5(base.encode(), usedforsecurity=False).hexdigest()))
    return urlencode(pairs)


HOOK = "/api/v1/webhooks/payfast-billing"
FORM = {"Content-Type": "application/x-www-form-urlencoded"}


async def test_checkout_form_is_a_signed_monthly_subscription(
    client: httpx.AsyncClient, billing_on: Any
) -> None:
    biz = await onboard(client)
    r = await client.post("/api/v1/billing/checkout", json={"plan": "starter"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["action"] == "https://sandbox.payfast.co.za/eng/process"
    f = out["fields"]
    assert (f["subscription_type"], f["frequency"], f["cycles"]) == ("1", "3", "0")
    assert f["amount"] == f["recurring_amount"] == "149.00"
    assert f["custom_str1"] == biz["id"] and f["custom_str2"] == "starter"
    assert f["notify_url"].endswith(HOOK)
    sig = f.pop("signature")
    assert sig == payfast.form_signature(f, MERCHANT["passphrase"])

    assert (await client.post("/api/v1/billing/checkout", json={"plan": "free"})).status_code == 422


async def test_checkout_is_off_without_merchant_account(client: httpx.AsyncClient) -> None:
    await onboard(client)
    r = await client.post("/api/v1/billing/checkout", json={"plan": "pro"})
    assert r.status_code == 503
    assert (await client.get("/api/v1/billing")).json()["billing_enabled"] is False


async def test_itn_activates_renews_and_cancels(
    client: httpx.AsyncClient, session_factory: SF, billing_on: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    biz = await onboard(client)
    await _end_trial(session_factory, biz["id"])

    # Bad signature and wrong amount are refused; nothing changes.
    bad = _itn(biz["id"], "starter", passphrase="nope")
    assert (await client.post(HOOK, content=bad, headers=FORM)).status_code == 401
    cheap = _itn(biz["id"], "starter", amount="1.00")
    assert (await client.post(HOOK, content=cheap, headers=FORM)).status_code == 400
    assert (await client.get("/api/v1/billing")).json()["state"] == "free"

    first = _itn(biz["id"], "starter")
    assert (await client.post(HOOK, content=first, headers=FORM)).status_code == 200
    info = (await client.get("/api/v1/billing")).json()
    assert info["state"] == "active" and info["plan"]["id"] == "starter"
    renews = datetime.fromisoformat(info["renews_at"])

    # PayFast retries the same notification: no second month.
    assert (await client.post(HOOK, content=first, headers=FORM)).status_code == 200
    assert (await client.get("/api/v1/billing")).json()["renews_at"] == info["renews_at"]

    # Next month's debit extends from the paid-up date.
    second = _itn(biz["id"], "starter", pf_id="2002")
    assert (await client.post(HOOK, content=second, headers=FORM)).status_code == 200
    renews2 = datetime.fromisoformat((await client.get("/api/v1/billing")).json()["renews_at"])
    assert renews2.date() == billing.add_month(renews).date()

    # Owner cancels: PayFast is told, and the plan runs to the end of the paid month.
    cancelled: list[str] = []

    async def cancel(token: str, **_: Any) -> None:
        cancelled.append(token)

    monkeypatch.setattr(payfast, "cancel_subscription", cancel)
    r = await client.post("/api/v1/billing/cancel")
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "cancelled" and r.json()["plan"]["id"] == "starter"
    assert cancelled == ["tok-1"]
    assert (await client.post("/api/v1/billing/cancel")).status_code == 409


async def test_switching_plans_cancels_the_old_debit(
    client: httpx.AsyncClient, billing_on: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    biz = await onboard(client)
    cancelled: list[str] = []

    async def cancel(token: str, **_: Any) -> None:
        cancelled.append(token)

    monkeypatch.setattr(payfast, "cancel_subscription", cancel)
    await client.post(HOOK, content=_itn(biz["id"], "starter"), headers=FORM)
    pro = _itn(biz["id"], "pro", amount="299.00", pf_id="3001", token="tok-2")
    assert (await client.post(HOOK, content=pro, headers=FORM)).status_code == 200
    assert (await client.get("/api/v1/billing")).json()["plan"]["id"] == "pro"
    assert cancelled == ["tok-1"]
