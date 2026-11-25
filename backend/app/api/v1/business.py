import uuid

from fastapi import APIRouter, HTTPException, UploadFile, status

from app.core.config import get_settings
from app.core.deps import BusinessAdmin, CurrentBusiness, CurrentUser, SessionDep
from app.integrations import storage
from app.models import Business, MembershipRole
from app.schemas.business import BusinessCreate, BusinessOut, BusinessSummary, BusinessUpdate
from app.services import business as business_service

router = APIRouter(tags=["business"])

# Accepted logo formats, identified by file signature rather than the client's content type.
# SVG is excluded on purpose: it can carry scripts.
_IMAGE_SIGNATURES: dict[str, tuple[bytes, str]] = {
    "png": (b"\x89PNG\r\n\x1a\n", "image/png"),
    "jpg": (b"\xff\xd8\xff", "image/jpeg"),
}


def _sniff_image(data: bytes) -> tuple[str, str] | None:
    for ext, (sig, mime) in _IMAGE_SIGNATURES.items():
        if data.startswith(sig):
            return ext, mime
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp", "image/webp"
    return None


def _out(business: Business, role: MembershipRole | None) -> BusinessOut:
    out = BusinessOut.model_validate(business)
    out.role = role
    return out


@router.post("/businesses", response_model=BusinessOut, status_code=status.HTTP_201_CREATED)
async def create_business(
    data: BusinessCreate, user: CurrentUser, session: SessionDep
) -> BusinessOut:
    business = await business_service.create_business(session, user, data)
    return _out(business, MembershipRole.owner)


@router.get("/businesses", response_model=list[BusinessSummary])
async def list_businesses(user: CurrentUser, session: SessionDep) -> list[BusinessSummary]:
    return await business_service.list_user_businesses(session, user)


@router.get("/business", response_model=BusinessOut)
async def get_business(ctx: CurrentBusiness) -> BusinessOut:
    return _out(ctx.business, ctx.role)


@router.patch("/business", response_model=BusinessOut)
async def update_business(
    data: BusinessUpdate, ctx: BusinessAdmin, session: SessionDep
) -> BusinessOut:
    try:
        business = await business_service.update_business(session, ctx, data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return _out(business, ctx.role)


@router.post("/business/logo", response_model=BusinessOut)
async def upload_logo(file: UploadFile, ctx: BusinessAdmin, session: SessionDep) -> BusinessOut:
    limit = get_settings().max_logo_bytes
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, "Logo must be 2 MB or less")
    sniffed = _sniff_image(data)
    if sniffed is None:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Logo must be a PNG, JPG or WebP image"
        )
    ext, mime = sniffed
    # New name per upload so browsers and PDFs never show a cached old logo.
    key = f"logos/{ctx.business_id}/logo-{uuid.uuid4().hex[:8]}.{ext}"
    url = await storage.put_object(key, data, mime)
    business = await business_service.set_logo(session, ctx, url)
    return _out(business, ctx.role)
