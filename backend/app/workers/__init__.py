"""ARQ background worker. Run with: uv run arq app.workers.WorkerSettings

Jobs:
- plan_reminders: daily at 08:00 SAST, prepares the day's payment reminders (milestone 4).
- monthly_reports: the 1st at 07:00 SAST, last month's report per business (5), then sent to
  owners on WhatsApp (7).
- send_whatsapp: delivers one queued WhatsApp message, retrying temporary failures (7).
"""

import uuid
from typing import Any, ClassVar

from arq import Retry, cron
from arq.connections import RedisSettings

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.services import reports, whatsapp
from app.services.documents import today_sa
from app.services.monthly_reports import generate_for_all
from app.services.reminders import plan_all_businesses


async def ping(ctx: dict[str, Any]) -> str:
    return "pong"


async def plan_reminders(ctx: dict[str, Any]) -> int:
    async with SessionLocal() as session:
        created = await plan_all_businesses(session, today_sa())
        # Businesses that chose automatic sending: off they go on WhatsApp.
        for message_id in await whatsapp.queue_auto_reminders(session, today_sa()):
            await whatsapp.dispatch(message_id)
        return created


async def monthly_reports(ctx: dict[str, Any]) -> int:
    today = today_sa()
    async with SessionLocal() as session:
        count = await generate_for_all(session, today)
        period = reports.shift_period(reports.period_of(today), -1)
        for message_id in await whatsapp.queue_monthly_reports(session, period):
            await whatsapp.dispatch(message_id)
        return count


async def send_whatsapp(ctx: dict[str, Any], message_id: str) -> str:
    final = ctx["job_try"] >= whatsapp.MAX_TRIES
    async with SessionLocal() as session:
        try:
            return await whatsapp.deliver(session, uuid.UUID(message_id), final_attempt=final)
        except whatsapp.TransientSendError:
            # 30s, 60s, 90s: rate limits and blips clear quickly.
            raise Retry(defer=30 * ctx["job_try"]) from None


async def delivery_photo(
    ctx: dict[str, Any], media_id: str, wa_message_id: str, phone: str, known: bool
) -> str:
    """Read a photo from WhatsApp: is it a signed delivery note? (milestone 13)"""
    async with SessionLocal() as session:
        try:
            return await whatsapp.process_photo(
                session, whatsapp.PhotoJob(media_id, wa_message_id, phone, known)
            )
        except whatsapp.TransientSendError:
            if ctx["job_try"] >= whatsapp.MAX_TRIES:
                return "unavailable"
            raise Retry(defer=30 * ctx["job_try"]) from None


class WorkerSettings:
    functions: ClassVar[list[Any]] = [
        ping,
        plan_reminders,
        monthly_reports,
        send_whatsapp,
        delivery_photo,
    ]
    max_tries = whatsapp.MAX_TRIES
    # 06:00 UTC = 08:00 Johannesburg: reminders are ready when the owner starts the day.
    cron_jobs: ClassVar[list[Any]] = [
        cron(plan_reminders, hour=6, minute=0),
        # 05:00 UTC on the 1st = 07:00 SAST: last month's report, before reminders.
        cron(monthly_reports, day=1, hour=5, minute=0),
    ]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
