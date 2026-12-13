"""The QR code on a delivery note, and reading it back from a photo.

The code holds a link, <app>/p/<token>. The token is the note's id plus a signature made with
QR_SIGNING_SECRET, so it can't be guessed or altered, and it says which business the note
belongs to even when the photo comes from a driver's phone we've never seen.
"""

import base64
import hashlib
import hmac
import io
import re
import uuid

import segno
import zxingcpp
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import get_settings

_LINK = re.compile(r"/p/([A-Za-z0-9_-]{38})(?![A-Za-z0-9_-])")
MAX_PIXELS = 50_000_000  # refuse decompression bombs
MAX_SIDE = 1800
_IMAGE_ERRORS = (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError)


class BadImageError(Exception):
    pass


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _sign(payload: str, secret: str) -> str:
    return _b64(hmac.new(secret.encode(), f"dn:{payload}".encode(), hashlib.sha256).digest()[:12])


def _secrets() -> list[str]:
    """Current secret first. Codes printed before QR_SIGNING_SECRET was set keep working."""
    s = get_settings()
    return [k for k in (s.qr_signing_secret, s.jwt_secret) if k]


def make_token(note_id: uuid.UUID) -> str:
    payload = _b64(note_id.bytes)
    return payload + _sign(payload, _secrets()[0])


def parse_token(token: str) -> uuid.UUID | None:
    if not re.fullmatch(r"[A-Za-z0-9_-]{38}", token):
        return None
    payload, sig = token[:22], token[22:]
    if not any(hmac.compare_digest(sig, _sign(payload, k)) for k in _secrets()):
        return None
    return uuid.UUID(bytes=base64.urlsafe_b64decode(payload + "=="))


def delivery_url(note_id: uuid.UUID) -> str:
    return f"{get_settings().frontend_url.rstrip('/')}/p/{make_token(note_id)}"


def qr_svg(note_id: uuid.UUID) -> str:
    """Inline SVG for the PDF. Error correction Q survives creases, pen marks and bad light."""
    out = io.BytesIO()
    segno.make(delivery_url(note_id), error="q", micro=False).save(
        out, kind="svg", xmldecl=False, border=2, omitsize=True
    )
    return out.getvalue().decode()


def clean_image(data: bytes) -> bytes:
    """Re-encode an upload as a reasonably sized JPEG.

    Proves it really is an image, turns it the right way up, and drops everything else in the
    file (camera metadata includes the location, which we only keep when it's given on purpose).
    """
    try:
        with Image.open(io.BytesIO(data)) as src:
            if src.width * src.height > MAX_PIXELS:
                raise BadImageError("That image is too large.")
            img: Image.Image = ImageOps.exif_transpose(src)
            if img.mode in ("RGBA", "LA", "P"):  # signatures are drawn on transparency
                rgba = img.convert("RGBA")
                img = Image.new("RGB", rgba.size, "white")
                img.paste(rgba, mask=rgba.getchannel("A"))
            img = img.convert("RGB")
            img.thumbnail((MAX_SIDE, MAX_SIDE))
            out = io.BytesIO()
            img.save(out, "JPEG", quality=82, optimize=True)
            return out.getvalue()
    except _IMAGE_ERRORS as exc:
        raise BadImageError("That file isn't a photo we can read.") from exc


def find_note_id(data: bytes) -> uuid.UUID | None:
    """The delivery note in a photo, from its QR code; None if there's no valid code."""
    try:
        with Image.open(io.BytesIO(data)) as src:
            if src.width * src.height > MAX_PIXELS:
                return None
            gray = ImageOps.exif_transpose(src).convert("L")
    except _IMAGE_ERRORS:
        return None
    attempts = [gray, ImageOps.autocontrast(gray, cutoff=2)]
    if max(gray.size) < 1600:  # WhatsApp shrinks photos; a small code reads better enlarged
        attempts.append(gray.resize((gray.width * 2, gray.height * 2)))
    for img in attempts:
        for code in zxingcpp.read_barcodes(img):
            m = _LINK.search(code.text)
            if m and (note_id := parse_token(m.group(1))):
                return note_id
    return None
