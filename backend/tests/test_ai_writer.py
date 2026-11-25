"""AI Writer and quote-from-text, with Claude faked (no network in tests)."""

import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.integrations import claude
from app.models import AiDocument, AiUsage
from app.services.formatting import format_zar
from tests.conftest import onboard

AI = "/api/v1/ai"
DRAFT = "## Summary\n\nWe'll **replace** the geyser.\n\n- Remove old unit\n- Install 150L\n"


class FakeStream:
    def __init__(self, owner: "FakeClaude") -> None:
        self.owner = owner

    async def __aenter__(self) -> "FakeStream":
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    @property
    def text_stream(self) -> Any:
        async def gen() -> Any:
            for i in range(0, len(self.owner.text), 12):
                yield self.owner.text[i : i + 12]

        return gen()

    async def get_final_message(self) -> Any:
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=self.owner.text)],
            model=self.owner.calls[-1]["model"],
            stop_reason=self.owner.stop_reason,
            usage=SimpleNamespace(input_tokens=900, output_tokens=200),
            _request_id="req_stream",
        )


class FakeClaude:
    def __init__(self) -> None:
        self.text, self.stop_reason = DRAFT, "end_turn"
        self.json_answer: dict[str, Any] = {}
        self.calls: list[dict[str, Any]] = []

    def stream(self, **kwargs: Any) -> FakeStream:
        self.calls.append(kwargs)
        return FakeStream(self)

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=json.dumps(self.json_answer))],
            stop_reason="end_turn",
            model=kwargs["model"],
            usage=SimpleNamespace(input_tokens=500, output_tokens=80),
            _request_id="req_q",
        )


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeClaude:
    f = FakeClaude()
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-test")
    monkeypatch.setattr(
        claude, "get_client", lambda: SimpleNamespace(beta=SimpleNamespace(messages=f))
    )
    return f


def events(body: str) -> list[tuple[str, dict[str, Any]]]:
    out = []
    for block in body.strip().split("\n\n"):
        name = block.split("\n")[0].removeprefix("event: ")
        data = json.loads(block.split("\n")[1].removeprefix("data: "))
        out.append((name, data))
    return out


async def _customer(client: httpx.AsyncClient) -> str:
    r = await client.post(
        "/api/v1/customers",
        json={
            "name": "Khumalo Construction",
            "contact_person": "Sipho Khumalo",
            "address": "1 Main Rd",
            "email": "sipho@khumalo.co.za",
        },
    )
    return str(r.json()["id"])


async def test_not_configured(client: httpx.AsyncClient) -> None:
    await onboard(client)
    assert (await client.get(f"{AI}/status")).json()["enabled"] is False
    r = await client.post(f"{AI}/generate", json={"kind": "letter", "brief": "hello"})
    assert r.status_code == 503
    assert (
        await client.post(f"{AI}/quote-from-text", json={"text": "paint 3 rooms"})
    ).status_code == 503


async def test_generate_streams_and_saves_draft(
    client: httpx.AsyncClient,
    fake: FakeClaude,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await onboard(client)
    cid = await _customer(client)
    body = {
        "kind": "proposal",
        "customer_id": cid,
        "brief": "Replace geyser, 150L",
        "tone": "friendly",
        "language": "af",
    }
    r = await client.post(f"{AI}/generate", json=body)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    evs = events(r.text)
    assert [n for n, _ in evs[:-1]] == ["delta"] * (len(evs) - 1)
    assert "".join(d["text"] for n, d in evs if n == "delta") == DRAFT
    name, done = evs[-1]
    assert name == "done" and done["truncated"] is False
    assert done["title"] == "Business proposal · Khumalo Construction"

    call = fake.calls[0]
    assert call["model"] == "claude-sonnet-5-5"
    assert call["fallbacks"] == "default"
    assert "Afrikaans" in call["system"]
    prompt = call["messages"][0]["content"]
    assert "Khumalo Construction" in prompt and "Sipho Khumalo" in prompt
    assert "Replace geyser, 150L" in prompt
    assert "sipho@khumalo.co.za" not in prompt  # contact details aren't needed, so not sent

    doc = (await client.get(f"{AI}/documents/{done['id']}")).json()
    assert doc["status"] == "draft"
    assert doc["content_md"] == DRAFT.strip()
    assert doc["prompt_inputs"]["language"] == "af"
    async with session_factory() as s:
        usage = (await s.execute(select(AiUsage))).scalars().one()
    assert (usage.feature, usage.input_tokens) == ("writer.proposal", 900)


async def test_payment_reminder_uses_fast_model_and_invoice_context(
    client: httpx.AsyncClient,
    fake: FakeClaude,
) -> None:
    await onboard(client)
    cid = await _customer(client)
    r = await client.post(f"{AI}/generate", json={"kind": "payment_reminder", "customer_id": cid})
    assert r.status_code == 422  # a reminder needs an invoice

    inv = (
        await client.post(
            "/api/v1/invoices",
            json={"customer_id": cid, "lines": [{"description": "Work", "unit_price": "1000"}]},
        )
    ).json()
    await client.post(f"/api/v1/invoices/{inv['id']}/send")
    fake.text = "Hi Sipho, a reminder that INV-000001 for R 1 150,00 is due."
    r = await client.post(
        f"{AI}/generate", json={"kind": "payment_reminder", "invoice_id": inv["id"], "tone": "firm"}
    )
    assert events(r.text)[-1][0] == "done"
    call = fake.calls[-1]
    assert call["model"] == "claude-haiku-5-5"
    assert "fallbacks" not in call  # no server-side fallback on Haiku
    assert "INV-000001" in call["messages"][0]["content"]
    assert format_zar("1150.00") in call["messages"][0]["content"]


async def test_context_is_tenant_scoped(client: httpx.AsyncClient, fake: FakeClaude) -> None:
    await onboard(client, "a@example.co.za")
    a_cid = await _customer(client)
    a_inv = (
        await client.post(
            "/api/v1/invoices",
            json={"customer_id": a_cid, "lines": [{"description": "x", "unit_price": "1"}]},
        )
    ).json()
    await onboard(client, "b@example.co.za")
    for body in (
        {"kind": "letter", "customer_id": a_cid},
        {"kind": "payment_reminder", "invoice_id": a_inv["id"]},
        {"kind": "letter", "template_id": a_inv["id"]},
    ):
        assert (await client.post(f"{AI}/generate", json=body)).status_code == 422, body
    assert fake.calls == []  # nothing was sent to the model


async def test_refusal_saves_nothing(
    client: httpx.AsyncClient,
    fake: FakeClaude,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    await onboard(client)
    fake.stop_reason, fake.text = "refusal", ""
    r = await client.post(f"{AI}/generate", json={"kind": "letter", "brief": "x"})
    assert events(r.text)[-1][0] == "error"
    async with session_factory() as s:
        assert (await s.execute(select(AiDocument))).scalars().all() == []
        assert len((await s.execute(select(AiUsage))).scalars().all()) == 1  # still billed


async def test_edit_export_and_templates(client: httpx.AsyncClient, fake: FakeClaude) -> None:
    await onboard(client)
    cid = await _customer(client)
    done = events(
        (
            await client.post(f"{AI}/generate", json={"kind": "cover_letter", "customer_id": cid})
        ).text
    )[-1][1]
    doc_id = done["id"]

    edited = (
        DRAFT + "\n<script>alert(1)</script>\n\n| Item | Price |\n|---|---|\n| Geyser | R 4 500 |\n"
    )
    r = await client.patch(
        f"{AI}/documents/{doc_id}",
        json={"content_md": edited, "status": "final", "title": "Cover letter"},
    )
    assert r.json()["status"] == "final"

    html = (
        await client.post(
            f"{AI}/render", json={"content_md": edited, "title": "T", "customer_id": cid}
        )
    ).text
    assert "<strong>replace</strong>" in html and "<li>Install 150L</li>" in html
    assert "<script>alert" not in html  # raw HTML in Markdown is escaped
    assert "<table>" in html
    assert "Khumalo Construction" in html

    pdf = await client.get(f"{AI}/documents/{doc_id}/pdf")
    assert pdf.content.startswith(b"%PDF")
    docx = await client.get(f"{AI}/documents/{doc_id}/docx")
    assert docx.content.startswith(b"PK")  # a .docx is a zip
    assert 'filename="Cover-letter.docx"' in docx.headers["content-disposition"]

    tpl = (await client.post(f"{AI}/documents/{doc_id}/template")).json()
    assert tpl["status"] == "template" and tpl["customer_id"] is None
    assert [
        d["id"] for d in (await client.get(f"{AI}/documents", params={"status": "template"})).json()
    ] == [tpl["id"]]
    assert tpl["id"] not in [d["id"] for d in (await client.get(f"{AI}/documents")).json()]

    copy = (await client.post(f"{AI}/templates/{tpl['id']}/use")).json()
    assert (copy["status"], copy["content_md"]) == ("draft", edited)
    # Generating "in the style of" a template sends the template text as an example.
    await client.post(f"{AI}/generate", json={"kind": "cover_letter", "template_id": tpl["id"]})
    assert "<style_example>" in fake.calls[-1]["messages"][0]["content"]

    assert (await client.delete(f"{AI}/documents/{doc_id}")).status_code == 204
    await onboard(client, "other@example.co.za")
    assert (await client.get(f"{AI}/documents/{tpl['id']}")).status_code == 404
    assert (await client.get(f"{AI}/documents/{tpl['id']}/docx")).status_code == 404


async def test_quote_from_text_uses_only_catalogue_prices(
    client: httpx.AsyncClient,
    fake: FakeClaude,
) -> None:
    await onboard(client, "other@example.co.za")
    foreign = (
        await client.post("/api/v1/products", json={"name": "Foreign", "unit_price": "1"})
    ).json()
    await onboard(client)
    paint = (
        await client.post(
            "/api/v1/products", json={"name": "Wall paint 5L", "unit_price": "650", "unit": "tin"}
        )
    ).json()
    fake.json_answer = {
        "lines": [
            {"product_id": paint["id"], "description": "Wall paint 5L", "qty": 3, "unit": "tin"},
            {
                "product_id": None,
                "description": "Labour: paint 3 rooms, 2 coats",
                "qty": 2.5,
                "unit": "day",
            },
            {"product_id": foreign["id"], "description": "Sneaky", "qty": 1, "unit": None},
            {"product_id": paint["id"], "description": "Paint again", "qty": 1, "unit": "tin"},
        ],
        "assumptions": ["3 rooms x 2 coats needs about 3 tins"],
    }
    r = await client.post(
        f"{AI}/quote-from-text", json={"text": "paint 3 rooms, 2 coats, supply paint"}
    )
    assert r.status_code == 200, r.text
    lines = r.json()["lines"]
    assert lines[0] == {
        "product_id": paint["id"],
        "description": "Wall paint 5L",
        "qty": "3.000",
        "unit": "tin",
        "unit_price": "650.00",
        "vat_applicable": True,
    }
    assert lines[1]["product_id"] is None and lines[1]["unit_price"] is None  # owner prices it
    assert lines[2]["product_id"] is None  # another business's product is never linked
    assert lines[2]["unit_price"] is None
    assert lines[3]["product_id"] is None  # the same product isn't linked twice
    assert r.json()["assumptions"] == ["3 rooms x 2 coats needs about 3 tins"]

    prompt = fake.calls[-1]["messages"][0]["content"]
    assert "Wall paint 5L" in prompt and "650" not in prompt  # prices never go to the model
    assert "Foreign" not in prompt
