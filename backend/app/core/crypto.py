"""Encryption at rest for secrets businesses give us (payment provider keys).

Fernet (AES-128-CBC + HMAC-SHA256). The key comes from SECRETS_KEY; in development, when it's
not set, one is derived from JWT_SECRET so the app runs out of the box. Production refuses to
store secrets without a real SECRETS_KEY.
"""

import base64
import hashlib
import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


class SecretsUnavailableError(Exception):
    pass


def _fernet() -> Fernet:
    s = get_settings()
    if s.secrets_key:
        return Fernet(s.secrets_key.encode())
    if s.is_production:
        raise SecretsUnavailableError("SECRETS_KEY must be set to store payment credentials.")
    derived = hashlib.sha256(f"bizassist-secrets:{s.jwt_secret}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(derived))


def encrypt_json(data: dict[str, Any]) -> str:
    return _fernet().encrypt(json.dumps(data).encode()).decode()


def decrypt_json(token: str) -> dict[str, Any]:
    try:
        data: dict[str, Any] = json.loads(_fernet().decrypt(token.encode()))
    except InvalidToken as exc:
        raise SecretsUnavailableError(
            "Stored credentials can't be read (SECRETS_KEY changed?)."
        ) from exc
    return data
