"""Forgot password, reset by email link, and change password (signed in).

- Asking for a reset never says whether the email has an account.
- A link works once, for RESET_MINUTES, and at most MAX_PER_HOUR are sent per account.
- Any reset or change signs out every other session (see User.session_version).
"""

import hashlib
import logging
import secrets
from datetime import UTC, datetime, timedelta
from html import escape

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import hash_password, verify_password
from app.integrations import email
from app.models import PasswordReset, User
from app.services import audit

log = logging.getLogger(__name__)

RESET_MINUTES = 60
MAX_PER_HOUR = 3
_EXPIRED = "This reset link has expired or was already used. Ask for a new one."


class PasswordError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _set_password(user: User, password: str) -> None:
    user.password_hash = hash_password(password)
    user.session_version += 1  # every existing session stops working
    user.password_changed_at = _now()


def reset_email(name: str, url: str) -> tuple[str, str, str]:
    """(subject, html, text)"""
    subject = "Reset your Biz-Assist password"
    text = (
        f"Hi {name},\n\n"
        "Someone (hopefully you) asked to reset the password for your Biz-Assist account.\n"
        f"Choose a new password here: {url}\n\n"
        f"This link works once and expires in {RESET_MINUTES} minutes. If you didn't ask for "
        "it, ignore this email: your password stays the same.\n\nBiz-Assist"
    )
    button = (
        "display:inline-block;background:#2c5bd9;color:#fff;padding:12px 20px;"
        "border-radius:12px;text-decoration:none;font-weight:600"
    )
    small = "color:#475569;font-size:13px"
    html = (
        '<div style="font-family:Inter,Arial,sans-serif;font-size:15px;color:#0f172a;'
        'max-width:520px">'
        f"<p>Hi {escape(name)},</p>"
        "<p>Someone (hopefully you) asked to reset the password for your Biz-Assist account.</p>"
        f'<p><a href="{escape(url)}" style="{button}">Choose a new password</a></p>'
        f'<p style="{small}">This link works once and expires in {RESET_MINUTES} minutes. '
        "If you didn't ask for it, ignore this email: your password stays the same.</p>"
        f'<p style="{small}">Biz-Assist</p></div>'
    )
    return subject, html, text


async def request_reset(session: AsyncSession, address: str) -> None:
    user = await session.scalar(select(User).where(User.email == address.strip().lower()))
    if user is None:
        return  # the same answer either way: no hint about who has an account
    recent = await session.scalar(
        select(func.count())
        .select_from(PasswordReset)
        .where(
            PasswordReset.user_id == user.id,
            PasswordReset.created_at >= _now() - timedelta(hours=1),
        )
    )
    if (recent or 0) >= MAX_PER_HOUR:
        log.info("Password reset limit reached for a user")
        return
    token = secrets.token_urlsafe(32)
    session.add(
        PasswordReset(
            user_id=user.id,
            token_hash=_hash(token),
            expires_at=_now() + timedelta(minutes=RESET_MINUTES),
        )
    )
    audit.record(
        session,
        action="user.password_reset_requested",
        entity_type="user",
        entity_id=user.id,
    )
    await session.commit()
    url = f"{get_settings().frontend_url.rstrip('/')}/reset-password?token={token}"
    subject, html, text = reset_email(user.name, url)
    try:
        await email.send_email(to=user.email, subject=subject, html=html, text=text)
    except email.EmailError:
        log.exception("Couldn't send a password reset email")


async def reset_password(session: AsyncSession, token: str, password: str) -> User:
    reset = await session.scalar(
        select(PasswordReset).where(PasswordReset.token_hash == _hash(token)).with_for_update()
    )
    if reset is None or reset.used_at is not None or _aware(reset.expires_at) <= _now():
        raise PasswordError(_EXPIRED)
    user = await session.get(User, reset.user_id)
    if user is None:
        raise PasswordError(_EXPIRED)
    _set_password(user, password)
    # This link and any other outstanding ones stop working.
    await session.execute(
        update(PasswordReset)
        .where(PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None))
        .values(used_at=_now())
    )
    audit.record(
        session,
        action="user.password_reset",
        entity_type="user",
        entity_id=user.id,
        user_id=user.id,
    )
    await session.commit()
    return user


async def change_password(session: AsyncSession, user: User, current: str, new: str) -> None:
    if not verify_password(current, user.password_hash):
        raise PasswordError("Your current password isn't right.")
    if current == new:
        raise PasswordError("Choose a different password from your current one.", 422)
    _set_password(user, new)
    audit.record(
        session,
        action="user.password_changed",
        entity_type="user",
        entity_id=user.id,
        user_id=user.id,
    )
    await session.commit()
