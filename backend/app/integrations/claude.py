"""Claude (Anthropic API) integration.

All prompts live in app/integrations/prompts/ as versioned Jinja files (CLAUDE.md §6).
Every call logs its token usage per business in `ai_usage`.
"""

import json
import logging
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import anthropic
from anthropic.types.beta import BetaMessageParam, BetaOutputConfigParam
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import AiUsage

log = logging.getLogger(__name__)

PROMPTS = Path(__file__).resolve().parent / "prompts"
_env = Environment(
    loader=FileSystemLoader(PROMPTS),
    undefined=StrictUndefined,  # a missing variable is a bug, not an empty string
    autoescape=False,  # noqa: S701 - prompts are plain text sent to the API, not HTML
    keep_trailing_newline=True,
)

LANGUAGES = {"en": "English", "af": "Afrikaans", "zu": "isiZulu", "xh": "isiXhosa"}


Effort = Literal["low", "medium", "high", "xhigh", "max"]


class ClaudeUnavailableError(Exception):
    """No API key configured, or the request failed / was declined. Callers fall back."""


@lru_cache
def get_client() -> anthropic.AsyncAnthropic:
    settings = get_settings()
    if not settings.claude_enabled:
        raise ClaudeUnavailableError("ANTHROPIC_API_KEY is not set")
    # Our .env is loaded by pydantic-settings, not by the SDK, so pass the key explicitly.
    return anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key, max_retries=2, timeout=120)


def render_prompt(name: str, **context: Any) -> str:
    return _env.get_template(name).render(**context)


@dataclass
class Completion:
    data: dict[str, Any]
    model: str


async def structured_completion(
    session: AsyncSession,
    *,
    business_id: uuid.UUID,
    feature: str,
    system: str,
    user: str,
    schema: dict[str, Any],
    effort: Effort = "medium",
    model: str | None = None,
) -> Completion:
    """One request with a JSON-schema-constrained answer. Logs usage; raises
    ClaudeUnavailableError on anything the caller should handle with a fallback."""
    settings = get_settings()
    client = get_client()
    messages: list[BetaMessageParam] = [{"role": "user", "content": user}]
    output_config: BetaOutputConfigParam = {
        "effort": effort,
        "format": {"type": "json_schema", "schema": schema},
    }
    try:
        response = await client.beta.messages.create(
            model=model or settings.claude_model,
            max_tokens=16000,
            system=system,
            messages=messages,
            output_config=output_config,
            # If a safety classifier declines, the API retries on a suitable model in the
            # same call instead of returning a refusal.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.RateLimitError as exc:
        raise ClaudeUnavailableError("Rate limited by the Claude API") from exc
    except anthropic.APIStatusError as exc:
        log.warning(
            "Claude API error %s (request %s)",
            exc.status_code,
            exc.response.headers.get("request-id"),
        )
        raise ClaudeUnavailableError(f"Claude API error {exc.status_code}") from exc
    except anthropic.APIConnectionError as exc:
        raise ClaudeUnavailableError("Couldn't reach the Claude API") from exc

    session.add(
        AiUsage(
            business_id=business_id,
            feature=feature,
            model=response.model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            request_id=getattr(response, "_request_id", None),
        )
    )
    await session.flush()

    if response.stop_reason == "refusal":
        raise ClaudeUnavailableError("The request was declined")
    if response.stop_reason == "max_tokens":
        raise ClaudeUnavailableError("The answer was cut off")
    text = next((b.text for b in response.content if b.type == "text"), None)
    if not text:
        raise ClaudeUnavailableError("Empty answer")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ClaudeUnavailableError("The answer wasn't valid JSON") from exc
    return Completion(data=data, model=response.model)


# --- monthly narrative ----------------------------------------------------------------


class Recommendation(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    detail: str = Field(min_length=10, max_length=600)


class Narrative(BaseModel):
    summary: str = Field(min_length=40, max_length=2500)
    recommendations: list[Recommendation] = Field(min_length=3, max_length=3)


NARRATIVE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "recommendations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"title": {"type": "string"}, "detail": {"type": "string"}},
                "required": ["title", "detail"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["summary", "recommendations"],
    "additionalProperties": False,
}

NARRATIVE_PROMPT_VERSION = "monthly_narrative.v1"


async def monthly_narrative(
    session: AsyncSession,
    *,
    business_id: uuid.UUID,
    business_name: str,
    metrics: dict[str, Any],
    period_label: str,
    end_label: str,
    language: str = "en",
) -> tuple[Narrative, str]:
    """Narrative + 3 recommendations from the computed metrics (never raw records)."""
    system = render_prompt(
        f"{NARRATIVE_PROMPT_VERSION}.system.j2", language_name=LANGUAGES.get(language, "English")
    )
    # Sorted keys keep the prompt byte-stable for the same metrics.
    user = render_prompt(
        f"{NARRATIVE_PROMPT_VERSION}.user.j2",
        business_name=business_name,
        period_label=period_label,
        end_label=end_label,
        partial=metrics.get("partial", False),
        metrics_json=json.dumps(metrics, sort_keys=True, indent=1),
    )
    completion = await structured_completion(
        session,
        business_id=business_id,
        feature="monthly_narrative",
        system=system,
        user=user,
        schema=NARRATIVE_SCHEMA,
        effort="medium",
    )
    try:
        return Narrative.model_validate(completion.data), completion.model
    except ValidationError as exc:
        raise ClaudeUnavailableError("The answer didn't have the expected shape") from exc


# --- streaming text -------------------------------------------------------------------


@dataclass
class StreamResult:
    """Sent last by `stream_text`, after all text chunks."""

    text: str
    model: str
    stop_reason: str | None
    input_tokens: int
    output_tokens: int
    request_id: str | None


async def stream_text(
    *,
    system: str,
    user: str,
    model: str,
    effort: Effort,
    max_tokens: int = 16000,
) -> AsyncIterator[str | StreamResult]:
    """Yield text chunks as Claude writes them, then one StreamResult.

    Raises ClaudeUnavailableError before the first chunk if the request can't start.
    """
    client = get_client()
    messages: list[BetaMessageParam] = [{"role": "user", "content": user}]
    output_config: BetaOutputConfigParam = {"effort": effort}
    # Server-side refusal fallbacks exist for Sonnet/Opus, not Haiku.
    extra: dict[str, Any] = (
        {}
        if "haiku" in model
        else {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    )
    try:
        async with client.beta.messages.stream(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=messages,
            output_config=output_config,
            **extra,
        ) as stream:
            async for chunk in stream.text_stream:
                yield chunk
            final = await stream.get_final_message()
    except anthropic.RateLimitError as exc:
        raise ClaudeUnavailableError("The AI service is busy. Try again in a minute.") from exc
    except anthropic.APIStatusError as exc:
        log.warning(
            "Claude API error %s (request %s)",
            exc.status_code,
            exc.response.headers.get("request-id"),
        )
        raise ClaudeUnavailableError("The AI service returned an error. Try again.") from exc
    except anthropic.APIConnectionError as exc:
        raise ClaudeUnavailableError("Couldn't reach the AI service.") from exc

    text = "".join(b.text for b in final.content if b.type == "text")
    yield StreamResult(
        text=text,
        model=final.model,
        stop_reason=final.stop_reason,
        input_tokens=final.usage.input_tokens,
        output_tokens=final.usage.output_tokens,
        request_id=getattr(final, "_request_id", None),
    )
