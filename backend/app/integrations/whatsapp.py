"""Meta WhatsApp Business Cloud API: sending, media, webhook signature and parsing.

Only transport lives here. What to send, to whom and when is in services/whatsapp.py.
Docs: https://developers.facebook.com/docs/whatsapp/cloud-api
"""

import hashlib
import hmac
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.config import get_settings

# Errors worth retrying: throttling, temporary outages, generic "try again later".
_TRANSIENT_CODES = {1, 2, 4, 17, 80007, 130429, 131000, 131016, 131048, 131056, 133004}

# Plain-language explanations for the errors owners actually hit.
_FRIENDLY = {
    131026: "This number isn't on WhatsApp, or can't receive messages right now.",
    131047: "More than 24 hours since the customer last messaged, so only an approved "
    "template can be sent.",
    131049: "WhatsApp didn't deliver this to keep the customer's experience healthy. "
    "Try again later.",
    131050: "The customer has stopped marketing messages from this number.",
    131030: "This number isn't on the allowed test list for your WhatsApp app yet.",
    132000: "The template's variables don't match the approved template.",
    132001: "This template isn't approved (or doesn't exist) in this language yet.",
    132015: "This template is paused because of low quality. Check WhatsApp Manager.",
    132016: "This template has been disabled. Check WhatsApp Manager.",
    190: "The WhatsApp access token has expired. Ask your administrator to renew it.",
    100: "WhatsApp rejected the request (invalid parameter).",
}


_MEDIA_HOSTS = (".fbsbx.com", ".facebook.com", ".whatsapp.net", ".fbcdn.net")


class WhatsAppError(Exception):
    def __init__(self, message: str, *, code: int | None = None, transient: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.transient = transient


class WhatsAppNotConfiguredError(WhatsAppError):
    def __init__(self) -> None:
        super().__init__("WhatsApp isn't set up on this server yet.")


def to_wa(phone_e164: str) -> str:
    """'+27821234567' -> '27821234567' (the API wants digits only)."""
    return phone_e164.lstrip("+")


def from_wa(wa_id: str) -> str:
    return "+" + re.sub(r"\D", "", wa_id)


_PARAM_WS = re.compile(r"\s+")


def clean_param(value: str, limit: int = 900) -> str:
    """Template parameters may not contain newlines, tabs or 4+ spaces in a row."""
    return _PARAM_WS.sub(" ", value).strip()[:limit] or "-"


def _client() -> httpx.AsyncClient:
    s = get_settings()
    if not s.whatsapp_enabled:
        raise WhatsAppNotConfiguredError
    return httpx.AsyncClient(
        base_url=f"{s.whatsapp_api_base.rstrip('/')}/{s.whatsapp_api_version}/",
        headers={"Authorization": f"Bearer {s.whatsapp_token}"},
        timeout=httpx.Timeout(30, connect=10),
    )


def _raise_for(response: httpx.Response) -> None:
    if response.is_success:
        return
    try:
        err = response.json().get("error", {})
    except ValueError:
        err = {}
    code = err.get("code")
    details = (err.get("error_data") or {}).get("details") or err.get("message") or response.text
    transient = response.status_code >= 500 or code in _TRANSIENT_CODES
    message = _FRIENDLY.get(code, f"WhatsApp error: {details}"[:400])
    raise WhatsAppError(message, code=code, transient=transient)


async def _post_message(payload: dict[str, Any]) -> str:
    s = get_settings()
    body = {"messaging_product": "whatsapp", "recipient_type": "individual", **payload}
    try:
        async with _client() as client:
            r = await client.post(f"{s.whatsapp_phone_number_id}/messages", json=body)
    except httpx.TransportError as exc:
        raise WhatsAppError("Couldn't reach WhatsApp. Trying again.", transient=True) from exc
    _raise_for(r)
    messages = r.json().get("messages") or [{}]
    wa_id: str | None = messages[0].get("id")
    if not wa_id:
        raise WhatsAppError("WhatsApp accepted the message but returned no id.")
    return wa_id


async def send_text(to: str, body: str) -> str:
    return await _post_message(
        {"to": to_wa(to), "type": "text", "text": {"preview_url": True, "body": body[:4096]}}
    )


async def send_document(to: str, media_id: str, filename: str, caption: str) -> str:
    return await _post_message(
        {
            "to": to_wa(to),
            "type": "document",
            "document": {"id": media_id, "filename": filename, "caption": caption[:1024]},
        }
    )


async def send_template(
    to: str,
    name: str,
    body_params: list[str],
    *,
    document: tuple[str, str] | None = None,  # (media_id, filename) for a document header
    button_param: str | None = None,  # dynamic suffix of the first URL button
    quick_replies: list[str] | None = None,  # payload sent back per quick-reply button
) -> str:
    components: list[dict[str, Any]] = []
    if document:
        media_id, filename = document
        components.append(
            {
                "type": "header",
                "parameters": [
                    {"type": "document", "document": {"id": media_id, "filename": filename}}
                ],
            }
        )
    if body_params:
        components.append(
            {
                "type": "body",
                "parameters": [{"type": "text", "text": clean_param(p)} for p in body_params],
            }
        )
    if button_param:
        components.append(
            {
                "type": "button",
                "sub_type": "url",
                "index": "0",
                "parameters": [{"type": "text", "text": button_param}],
            }
        )
    for i, payload in enumerate(quick_replies or []):
        components.append(
            {
                "type": "button",
                "sub_type": "quick_reply",
                "index": str(i),
                "parameters": [{"type": "payload", "payload": payload}],
            }
        )
    return await _post_message(
        {
            "to": to_wa(to),
            "type": "template",
            "template": {
                "name": name,
                "language": {"code": get_settings().whatsapp_template_language},
                "components": components,
            },
        }
    )


async def upload_media(content: bytes, filename: str, mime: str = "application/pdf") -> str:
    """Upload a file to WhatsApp; the returned id can be sent for 30 days."""
    s = get_settings()
    try:
        async with _client() as client:
            r = await client.post(
                f"{s.whatsapp_phone_number_id}/media",
                data={"messaging_product": "whatsapp", "type": mime},
                files={"file": (filename, content, mime)},
            )
    except httpx.TransportError as exc:
        raise WhatsAppError("Couldn't reach WhatsApp. Trying again.", transient=True) from exc
    _raise_for(r)
    media_id: str = r.json()["id"]
    return media_id


async def download_media(media_id: str) -> tuple[bytes, str]:
    """Fetch inbound media (customers send proof-of-payment photos and PDFs)."""
    try:
        async with _client() as client:
            meta = await client.get(media_id)
            _raise_for(meta)
            info = meta.json()
            # The download URL is on a Meta CDN host and needs the same bearer token, so make
            # sure the token only ever goes to Meta (or the configured API host).
            url = httpx.URL(info["url"])
            api_host = httpx.URL(get_settings().whatsapp_api_base).host
            trusted = url.host == api_host or url.host.endswith(_MEDIA_HOSTS)
            if url.scheme not in ("https", "http") or not trusted:
                raise WhatsAppError("WhatsApp returned an unexpected media address.")
            file = await client.get(url)
            _raise_for(file)
    except httpx.TransportError as exc:
        raise WhatsAppError("Couldn't reach WhatsApp.", transient=True) from exc
    return file.content, info.get("mime_type") or "application/octet-stream"


# --- webhooks -------------------------------------------------------------------------


def verify_signature(raw_body: bytes, header: str | None, app_secret: str) -> bool:
    """Meta signs each webhook post: X-Hub-Signature-256: sha256=<hex HMAC of the raw body>."""
    if not app_secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


@dataclass
class InboundMessage:
    wa_message_id: str
    phone: str  # E.164
    profile_name: str | None
    at: datetime
    type: str
    text: str  # what to show in the conversation
    media_id: str | None = None
    media_mime: str | None = None
    media_filename: str | None = None
    payload: str | None = None  # which quick-reply button was tapped


@dataclass
class StatusUpdate:
    wa_message_id: str
    status: str  # sent | delivered | read | failed
    at: datetime
    error: str | None = None


@dataclass
class WebhookBatch:
    messages: list[InboundMessage] = field(default_factory=list)
    statuses: list[StatusUpdate] = field(default_factory=list)


def _ts(value: Any) -> datetime:
    try:
        return datetime.fromtimestamp(int(value), UTC)
    except (TypeError, ValueError):
        return datetime.now(UTC)


_MEDIA_LABEL = {
    "image": "Photo",
    "document": "Document",
    "audio": "Voice note",
    "video": "Video",
    "sticker": "Sticker",
}


def _message_text(m: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    """Readable text for any inbound message type, plus the media block if there is one."""
    kind = m.get("type", "unknown")
    if kind == "text":
        return (m.get("text") or {}).get("body", ""), None
    if kind in _MEDIA_LABEL:
        media = m.get(kind) or {}
        label = _MEDIA_LABEL[kind]
        extra = media.get("caption") or media.get("filename") or ""
        return (f"{label}: {extra}" if extra else label), media
    if kind == "button":  # quick-reply button on a template
        return (m.get("button") or {}).get("text", ""), None
    if kind == "interactive":
        inter = m.get("interactive") or {}
        reply = inter.get("button_reply") or inter.get("list_reply") or {}
        return reply.get("title", ""), None
    if kind == "location":
        loc = m.get("location") or {}
        where = loc.get("name") or loc.get("address") or ""
        return f"Location: {where}".strip(": "), None
    if kind == "reaction":
        return f"Reacted {(m.get('reaction') or {}).get('emoji', '')}".strip(), None
    if kind == "contacts":
        return "Shared a contact", None
    return "Message type not supported here: open WhatsApp to see it", None


def parse_webhook(payload: dict[str, Any], phone_number_id: str) -> WebhookBatch:
    """Pull inbound messages and delivery statuses for *our* number out of a webhook post."""
    batch = WebhookBatch()
    if payload.get("object") != "whatsapp_business_account":
        return batch
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            if change.get("field") != "messages":
                continue
            value = change.get("value") or {}
            metadata = value.get("metadata") or {}
            if phone_number_id and metadata.get("phone_number_id") != phone_number_id:
                continue  # another number on the same app
            names = {
                c.get("wa_id"): (c.get("profile") or {}).get("name")
                for c in value.get("contacts") or []
            }
            for m in value.get("messages") or []:
                if not m.get("id") or not m.get("from"):
                    continue
                text, media = _message_text(m)
                batch.messages.append(
                    InboundMessage(
                        wa_message_id=m["id"],
                        phone=from_wa(m["from"]),
                        profile_name=names.get(m["from"]),
                        at=_ts(m.get("timestamp")),
                        type=m.get("type", "unknown"),
                        text=text,
                        media_id=(media or {}).get("id"),
                        media_mime=(media or {}).get("mime_type"),
                        media_filename=(media or {}).get("filename"),
                        payload=(m.get("button") or {}).get("payload"),
                    )
                )
            for st in value.get("statuses") or []:
                if not st.get("id") or not st.get("status"):
                    continue
                error = None
                if st.get("errors"):
                    e = st["errors"][0]
                    error = _FRIENDLY.get(
                        e.get("code"),
                        (e.get("error_data") or {}).get("details")
                        or e.get("message")
                        or e.get("title"),
                    )
                batch.statuses.append(
                    StatusUpdate(
                        wa_message_id=st["id"],
                        status=st["status"],
                        at=_ts(st.get("timestamp")),
                        error=error,
                    )
                )
    return batch
