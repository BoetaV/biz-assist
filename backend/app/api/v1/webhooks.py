"""Inbound webhooks. No user session here: each provider proves itself with a signature."""

import hmac
import json
import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from app.core.config import get_settings
from app.core.crypto import SecretsUnavailableError
from app.core.deps import SessionDep
from app.integrations import whatsapp as wa
from app.services import billing, payments
from app.services import whatsapp as svc

router = APIRouter(prefix="/webhooks", tags=["webhooks"])
log = logging.getLogger(__name__)


@router.get("/whatsapp", response_class=PlainTextResponse)
async def verify_whatsapp(
    mode: Annotated[str | None, Query(alias="hub.mode")] = None,
    token: Annotated[str | None, Query(alias="hub.verify_token")] = None,
    challenge: Annotated[str | None, Query(alias="hub.challenge")] = None,
) -> str:
    """Meta calls this once when the webhook is set up and expects the challenge back."""
    expected = get_settings().whatsapp_verify_token
    if (
        mode == "subscribe"
        and expected
        and token
        and hmac.compare_digest(token, expected)
        and challenge
    ):
        return challenge
    raise HTTPException(403, "Verification failed")


@router.post("/whatsapp")
async def receive_whatsapp(
    request: Request,
    session: SessionDep,
    dispatcher: Annotated[svc.Dispatcher, Depends(svc.get_dispatcher)],
    photo_dispatcher: Annotated[svc.PhotoDispatcher, Depends(svc.get_photo_dispatcher)],
    signature: Annotated[str | None, Header(alias="X-Hub-Signature-256")] = None,
) -> dict[str, int]:
    settings = get_settings()
    raw = await request.body()
    # Always check the signature on the exact bytes Meta sent, before parsing anything.
    if not wa.verify_signature(raw, signature, settings.whatsapp_app_secret):
        raise HTTPException(401, "Invalid signature")
    try:
        payload = json.loads(raw)
    except ValueError:
        raise HTTPException(400, "Invalid JSON") from None
    batch = wa.parse_webhook(payload, settings.whatsapp_phone_number_id)
    counts = await svc.handle_webhook(session, batch, dispatcher, photo_dispatcher)
    if counts["unrouted"]:
        log.info("WhatsApp webhook: %s message(s) from unknown numbers", counts["unrouted"])
    # 200 quickly, whatever happened: Meta retries anything else for days.
    return counts


# --- payments (milestone 8) -------------------------------------------------------------
# Each business's own account posts to its own URL, so we know whose secret checks the
# signature. Errors other than "bad request" return non-2xx so the provider retries.


@router.post("/yoco/{business_id}")
async def receive_yoco(
    business_id: uuid.UUID, request: Request, session: SessionDep
) -> dict[str, str]:
    raw = await request.body()
    headers = {k.lower(): v for k, v in request.headers.items()}
    try:
        result = await payments.handle_yoco_event(session, business_id, raw, headers)
    except payments.PaymentsError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    except SecretsUnavailableError:
        raise HTTPException(503, "Try again later") from None
    except ValueError:
        raise HTTPException(400, "Invalid JSON") from None
    log.info("Yoco webhook for %s: %s", business_id, result)
    return {"result": result}


@router.post("/payfast/{business_id}")
async def receive_payfast(
    business_id: uuid.UUID, request: Request, session: SessionDep
) -> PlainTextResponse:
    # Keep the fields in the order PayFast sent them: the signature depends on it.
    from urllib.parse import parse_qsl

    raw = (await request.body()).decode("utf-8", errors="replace")
    pairs = parse_qsl(raw, keep_blank_values=True)
    try:
        result = await payments.handle_payfast_itn(session, business_id, pairs)
    except payments.PaymentsError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    except SecretsUnavailableError:
        raise HTTPException(503, "Try again later") from None
    log.info("PayFast ITN for %s: %s", business_id, result)
    return PlainTextResponse("OK")


@router.post("/payfast-billing")
async def receive_payfast_billing(request: Request, session: SessionDep) -> PlainTextResponse:
    """Biz-Assist's own subscription charges and cancellations (services/billing.py)."""
    from urllib.parse import parse_qsl

    raw = (await request.body()).decode("utf-8", errors="replace")
    pairs = parse_qsl(raw, keep_blank_values=True)
    try:
        result = await billing.handle_itn(session, pairs)
    except billing.BillingError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    log.info("PayFast billing ITN: %s", result)
    return PlainTextResponse("OK")
