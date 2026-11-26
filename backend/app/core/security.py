import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from fastapi import Response
from pwdlib import PasswordHash

from app.core.config import get_settings

TokenType = Literal["access", "refresh"]

ACCESS_COOKIE = "ba_access"
REFRESH_COOKIE = "ba_refresh"
# Non-secret hint the frontend middleware reads to decide whether to show the app or the
# login page. It grants nothing: every API call is still checked against the httpOnly tokens.
SESSION_HINT_COOKIE = "ba_session"
REFRESH_COOKIE_PATH = "/api/v1/auth"

_hasher = PasswordHash.recommended()
# Verified against when the email doesn't exist so login timing doesn't reveal accounts.
_DUMMY_HASH = _hasher.hash("not-a-real-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if password_hash is None:
        _hasher.verify(password, _DUMMY_HASH)
        return False
    return _hasher.verify(password, password_hash)


def create_token(user_id: uuid.UUID, token_type: TokenType, version: int = 0) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    ttl = (
        timedelta(minutes=settings.access_token_ttl_minutes)
        if token_type == "access"  # noqa: S105 - token kind, not a password
        else timedelta(days=settings.refresh_token_ttl_days)
    )
    payload = {
        "sub": str(user_id),
        "typ": token_type,
        "iat": now,
        "exp": now + ttl,
        "jti": uuid.uuid4().hex,
        "ver": version,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str, expected_type: TokenType) -> uuid.UUID:
    """Return the user id in the token, or raise jwt.InvalidTokenError."""
    return decode_claims(token, expected_type)[0]


def decode_claims(token: str, expected_type: TokenType) -> tuple[uuid.UUID, int]:
    """(user id, session version), or raise jwt.InvalidTokenError."""
    settings = get_settings()
    payload = jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=[settings.jwt_algorithm],
        options={"require": ["sub", "typ", "exp"]},
    )
    if payload.get("typ") != expected_type:
        raise jwt.InvalidTokenError("wrong token type")
    try:
        return uuid.UUID(payload["sub"]), int(payload.get("ver", 0))
    except (ValueError, TypeError) as exc:
        raise jwt.InvalidTokenError("bad subject") from exc


def set_auth_cookies(response: Response, user_id: uuid.UUID, version: int = 0) -> None:
    settings = get_settings()
    secure = settings.cookie_secure
    access_age = settings.access_token_ttl_minutes * 60
    refresh_age = settings.refresh_token_ttl_days * 86400
    response.set_cookie(
        ACCESS_COOKIE,
        create_token(user_id, "access", version),
        max_age=access_age,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        REFRESH_COOKIE,
        create_token(user_id, "refresh", version),
        max_age=refresh_age,
        httponly=True,
        secure=secure,
        samesite="lax",
        path=REFRESH_COOKIE_PATH,
    )
    response.set_cookie(
        SESSION_HINT_COOKIE, "1", max_age=refresh_age, secure=secure, samesite="lax", path="/"
    )


def clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)
    response.delete_cookie(SESSION_HINT_COOKIE, path="/")
