"""Signed, read-only links to a document, for customers who get it on WhatsApp.

A token is short enough to sit at the end of a template's URL button:
    <kind letter><22-char base64url id><16-char base64url HMAC>
It grants read-only access to that one document and nothing else; nothing is stored, so a link
lives as long as the document does (void and draft documents are never shown).
"""

import base64
import hashlib
import hmac
import uuid
from typing import Literal

from app.core.config import get_settings

ShareKind = Literal["invoice", "quote", "statement"]
_LETTER: dict[str, ShareKind] = {"i": "invoice", "q": "quote", "s": "statement"}
_OF_KIND = {v: k for k, v in _LETTER.items()}


class InvalidShareTokenError(Exception):
    pass


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sig(payload: str) -> str:
    key = get_settings().jwt_secret.encode()
    return _b64(hmac.new(key, f"share:{payload}".encode(), hashlib.sha256).digest()[:12])


def make_token(kind: ShareKind, object_id: uuid.UUID) -> str:
    payload = _OF_KIND[kind] + _b64(object_id.bytes)
    return payload + _sig(payload)


def parse_token(token: str) -> tuple[ShareKind, uuid.UUID]:
    if len(token) != 39 or token[0] not in _LETTER:
        raise InvalidShareTokenError
    payload, sig = token[:23], token[23:]
    if not hmac.compare_digest(sig, _sig(payload)):
        raise InvalidShareTokenError
    try:
        object_id = uuid.UUID(bytes=_unb64(payload[1:]))
    except ValueError:
        raise InvalidShareTokenError from None
    return _LETTER[payload[0]], object_id


def share_url(kind: ShareKind, object_id: uuid.UUID) -> str:
    return f"{get_settings().frontend_url.rstrip('/')}/d/{make_token(kind, object_id)}"
