"""Shared bits for the quotes and invoices routers."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import HTTPException, Response
from fastapi.responses import HTMLResponse

from app.services.documents import DocumentError, NotFoundError

# The preview is our own template with all user content escaped; this CSP is defence in depth
# for anyone opening the endpoint directly: no scripts, no forms, images only.
_PREVIEW_CSP = (
    "default-src 'none'; img-src 'self' https: data:; style-src 'unsafe-inline'; "
    "base-uri 'none'; form-action 'none'"
)


def html_response(html: str) -> HTMLResponse:
    return HTMLResponse(html, headers={"Content-Security-Policy": _PREVIEW_CSP})


def pdf_response(pdf: bytes, filename: str, *, download: bool) -> Response:
    disposition = "attachment" if download else "inline"
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'{disposition}; filename="{filename}"'},
    )


@asynccontextmanager
async def errors(noun: str) -> AsyncIterator[None]:
    """Map service errors to HTTP responses."""
    try:
        yield
    except NotFoundError:
        raise HTTPException(404, f"{noun} not found") from None
    except DocumentError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
