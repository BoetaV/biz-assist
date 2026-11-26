import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.db import get_session
from app.core.security import ACCESS_COOKIE, decode_claims
from app.models import Business, Membership, MembershipRole, User

SessionDep = Annotated[AsyncSession, Depends(get_session)]

_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated",
    headers={"WWW-Authenticate": "Bearer"},
)


def _token_from_request(request: Request) -> str | None:
    token = request.cookies.get(ACCESS_COOKIE)
    if token:
        return token
    auth = request.headers.get("Authorization", "")
    scheme, _, value = auth.partition(" ")
    if scheme.lower() == "bearer" and value:
        return value
    return None


async def get_current_user(request: Request, session: SessionDep) -> User:
    token = _token_from_request(request)
    if not token:
        raise _UNAUTHORIZED
    try:
        user_id, version = decode_claims(token, "access")
    except jwt.InvalidTokenError:
        raise _UNAUTHORIZED from None
    user = await session.get(User, user_id)
    if user is None or version != user.session_version:  # signed out by a password change
        raise _UNAUTHORIZED
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


@dataclass(frozen=True, slots=True)
class BusinessContext:
    """The tenant for this request. Every business-scoped query filters by `business.id`."""

    user: User
    business: Business
    membership: Membership

    @property
    def business_id(self) -> uuid.UUID:
        return self.business.id

    @property
    def role(self) -> MembershipRole:
        return self.membership.role


# Accountants (milestone 12) only read...
_READ_METHODS = {"GET", "HEAD", "OPTIONS"}
# ...and they don't see customers' private WhatsApp conversations (POPIA: least access).
_ACCOUNTANT_HIDDEN = ("/api/v1/whatsapp/",)


def _check_accountant(request: Request) -> None:
    path = request.url.path
    if any(path.startswith(p) for p in _ACCOUNTANT_HIDDEN):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Accountants can't see WhatsApp messages")
    if request.method not in _READ_METHODS:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Accountants have read-only access")


async def get_current_business(
    request: Request,
    user: CurrentUser,
    session: SessionDep,
    x_business_id: Annotated[uuid.UUID | None, Header()] = None,
) -> BusinessContext:
    stmt = (
        select(Membership)
        .options(selectinload(Membership.business))
        .where(Membership.user_id == user.id)
    )
    if x_business_id is not None:
        stmt = stmt.where(Membership.business_id == x_business_id)
    stmt = stmt.order_by(Membership.created_at).limit(1)
    membership = (await session.execute(stmt)).scalar_one_or_none()

    if membership is None:
        if x_business_id is not None:
            # Same response whether the business doesn't exist or isn't theirs.
            raise HTTPException(status.HTTP_403_FORBIDDEN, "No access to this business")
        raise HTTPException(status.HTTP_409_CONFLICT, "onboarding_required")
    if membership.role is MembershipRole.accountant:
        _check_accountant(request)
    return BusinessContext(user=user, business=membership.business, membership=membership)


CurrentBusiness = Annotated[BusinessContext, Depends(get_current_business)]


def require_role(
    *roles: MembershipRole,
) -> Callable[[BusinessContext], Awaitable[BusinessContext]]:
    async def _check(ctx: CurrentBusiness) -> BusinessContext:
        if ctx.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role can't do this")
        return ctx

    return _check


BusinessAdmin = Annotated[
    BusinessContext, Depends(require_role(MembershipRole.owner, MembershipRole.admin))
]
