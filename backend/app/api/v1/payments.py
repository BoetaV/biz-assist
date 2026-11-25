"""Online payments settings and payment links (owner side)."""

import uuid

from fastapi import APIRouter, HTTPException, status

from app.core.crypto import SecretsUnavailableError
from app.core.deps import BusinessAdmin, CurrentBusiness, SessionDep
from app.models import PaymentProvider
from app.schemas.payments import (
    PayFastConnectIn,
    PaymentAccountOut,
    PaymentLinkOut,
    PaymentSettingsOut,
    PreferredIn,
    YocoConnectIn,
)
from app.services import payments as svc

router = APIRouter(tags=["payments"])


def _err(exc: svc.PaymentsError | SecretsUnavailableError) -> HTTPException:
    if isinstance(exc, SecretsUnavailableError):
        return HTTPException(503, str(exc))
    return HTTPException(exc.status_code, exc.message)


async def _settings(ctx: CurrentBusiness, session: SessionDep) -> PaymentSettingsOut:
    accounts = await svc.accounts(session, ctx.business_id)
    preferred = ctx.business.payment_provider
    return PaymentSettingsOut(
        accounts=[PaymentAccountOut.model_validate(a) for a in accounts],
        preferred=PaymentProvider(preferred) if preferred else None,
        yoco_webhook_url=svc.yoco_webhook_url(ctx.business_id),
        payfast_notify_url=svc.payfast_notify_url(ctx.business_id),
    )


@router.get("/payments/settings", response_model=PaymentSettingsOut)
async def get_settings(ctx: CurrentBusiness, session: SessionDep) -> PaymentSettingsOut:
    return await _settings(ctx, session)


@router.post("/payments/yoco", response_model=PaymentSettingsOut)
async def connect_yoco(
    data: YocoConnectIn, ctx: BusinessAdmin, session: SessionDep
) -> PaymentSettingsOut:
    try:
        await svc.connect_yoco(session, ctx, data.secret_key)
    except (svc.PaymentsError, SecretsUnavailableError) as exc:
        raise _err(exc) from None
    return await _settings(ctx, session)


@router.post("/payments/payfast", response_model=PaymentSettingsOut)
async def connect_payfast(
    data: PayFastConnectIn, ctx: BusinessAdmin, session: SessionDep
) -> PaymentSettingsOut:
    try:
        await svc.connect_payfast(
            session,
            ctx,
            merchant_id=data.merchant_id,
            merchant_key=data.merchant_key,
            passphrase=data.passphrase,
            sandbox=data.sandbox,
        )
    except (svc.PaymentsError, SecretsUnavailableError) as exc:
        raise _err(exc) from None
    return await _settings(ctx, session)


@router.delete("/payments/{provider}", response_model=PaymentSettingsOut)
async def disconnect(
    provider: PaymentProvider, ctx: BusinessAdmin, session: SessionDep
) -> PaymentSettingsOut:
    await svc.disconnect(session, ctx, provider)
    return await _settings(ctx, session)


@router.put("/payments/preferred", response_model=PaymentSettingsOut)
async def preferred(
    data: PreferredIn, ctx: BusinessAdmin, session: SessionDep
) -> PaymentSettingsOut:
    try:
        await svc.set_preferred(session, ctx, data.provider)
    except svc.PaymentsError as exc:
        raise _err(exc) from None
    return await _settings(ctx, session)


@router.get("/invoices/{invoice_id}/payment-links", response_model=list[PaymentLinkOut])
async def invoice_links(
    invoice_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep
) -> list[PaymentLinkOut]:
    rows = await svc.links_for_invoice(session, ctx.business_id, invoice_id)
    return [PaymentLinkOut.model_validate(r) for r in rows]


@router.get("/payments/attention", response_model=list[PaymentLinkOut])
async def attention(ctx: CurrentBusiness, session: SessionDep) -> list[PaymentLinkOut]:
    """Online payments the owner needs to look at (overpaid, or paid on a closed invoice)."""
    rows = await svc.attention_links(session, ctx.business_id)
    return [PaymentLinkOut.model_validate(r) for r in rows]


@router.post(
    "/payments/links/{link_id}/resolve",
    response_model=PaymentLinkOut,
    status_code=status.HTTP_200_OK,
)
async def resolve(link_id: uuid.UUID, ctx: BusinessAdmin, session: SessionDep) -> PaymentLinkOut:
    try:
        return PaymentLinkOut.model_validate(await svc.resolve_link(session, ctx, link_id))
    except svc.PaymentsError as exc:
        raise _err(exc) from None
