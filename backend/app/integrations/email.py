"""Transactional email through Resend (https://resend.com/docs/api-reference/emails/send-email).

Without RESEND_API_KEY nothing is sent: development logs the message so links can still be
followed locally; elsewhere we only log that email isn't configured (never the content, which
may hold a one-time link).
"""

import logging

import httpx

from app.core.config import get_settings

log = logging.getLogger(__name__)


class EmailError(Exception):
    pass


async def send_email(*, to: str, subject: str, html: str, text: str) -> bool:
    """Send one email. Returns False when email isn't configured; raises EmailError on failure."""
    s = get_settings()
    if not s.email_enabled:
        if s.environment in ("development", "test"):
            log.info("Email not configured; would send to %s: %s\n%s", to, subject, text)
        else:
            log.warning("Email not configured (RESEND_API_KEY); '%s' was not sent", subject)
        return False
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15, connect=5)) as client:
            r = await client.post(
                f"{s.resend_api_base.rstrip('/')}/emails",
                headers={"Authorization": f"Bearer {s.resend_api_key}"},
                json={
                    "from": s.email_from,
                    "to": [to],
                    "subject": subject,
                    "html": html,
                    "text": text,
                },
            )
    except httpx.TransportError as exc:
        raise EmailError("Couldn't reach the email service") from exc
    if r.status_code >= 400:
        log.error("Resend refused an email (%s): %s", r.status_code, r.text[:300])
        raise EmailError(f"Email service error ({r.status_code})")
    return True
