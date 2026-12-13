"""Team members and invitations (milestone 10).

Who may do what:
- owner: invite admins and staff, change roles, remove anyone but themselves.
- admin: invite and remove staff and accountants.
- staff: see the team.
Invitations are links (shared by the owner on WhatsApp or email) valid for INVITE_DAYS. They
can only be accepted by someone signed in with the invited email address, so a forwarded link
is useless to anyone else. Seats come from the plan; pending invitations hold a seat.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.deps import BusinessContext
from app.models import Business, Invitation, Membership, MembershipRole, User
from app.services import audit, plans

INVITE_DAYS = 7
# Roles that use a paid seat (accountants are free: see milestone 12).
SEAT_ROLES = (MembershipRole.owner, MembershipRole.admin, MembershipRole.staff)


class TeamError(Exception):
    def __init__(self, message: str, status_code: int = 409) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def invite_url(token: str) -> str:
    return f"{get_settings().frontend_url.rstrip('/')}/invite/{token}"


def can_invite(actor: MembershipRole, role: MembershipRole) -> bool:
    if role is MembershipRole.owner:
        return False
    if actor is MembershipRole.owner:
        return True
    return actor is MembershipRole.admin and role in (
        MembershipRole.staff,
        MembershipRole.accountant,
    )


def can_remove(actor: MembershipRole, target: MembershipRole) -> bool:
    if target is MembershipRole.owner:
        return False
    if actor is MembershipRole.owner:
        return True
    return actor is MembershipRole.admin and target in (
        MembershipRole.staff,
        MembershipRole.accountant,
    )


def _pending(business_id: uuid.UUID, now: datetime) -> list[object]:
    return [
        Invitation.business_id == business_id,
        Invitation.accepted_at.is_(None),
        Invitation.revoked_at.is_(None),
        Invitation.expires_at > now,
    ]


async def members(session: AsyncSession, business_id: uuid.UUID) -> list[Membership]:
    return list(
        (
            await session.execute(
                select(Membership)
                .options(selectinload(Membership.user))
                .where(Membership.business_id == business_id)
                .order_by(Membership.created_at)
            )
        ).scalars()
    )


async def pending_invites(session: AsyncSession, business_id: uuid.UUID) -> list[Invitation]:
    now = plans.now_utc()
    return list(
        (
            await session.execute(
                select(Invitation)
                .where(*_pending(business_id, now))  # type: ignore[arg-type]
                .order_by(Invitation.created_at)
            )
        ).scalars()
    )


async def seats_used(session: AsyncSession, business_id: uuid.UUID) -> int:
    now = plans.now_utc()
    people = await session.scalar(
        select(func.count())
        .select_from(Membership)
        .where(Membership.business_id == business_id, Membership.role.in_(SEAT_ROLES))
    )
    invites = await session.scalar(
        select(func.count())
        .select_from(Invitation)
        .where(
            *_pending(business_id, now),  # type: ignore[arg-type]
            Invitation.role.in_([r.value for r in SEAT_ROLES]),
        )
    )
    return int(people or 0) + int(invites or 0)


async def _check_seat(session: AsyncSession, business: Business, role: MembershipRole) -> None:
    if role not in SEAT_ROLES:
        return
    plan = plans.effective_plan(business)
    if await seats_used(session, business.id) >= plan.seats:
        raise plans.PlanLimitError(
            f"The {plan.name} plan includes {plan.seats} "
            f"{'person' if plan.seats == 1 else 'people'}. Upgrade to add more of your team.",
            "seats",
        )


@dataclass
class NewInvite:
    invitation: Invitation
    url: str


async def invite(
    session: AsyncSession, ctx: BusinessContext, email: str, role: MembershipRole
) -> NewInvite:
    email = email.strip().lower()
    if not can_invite(ctx.role, role):
        raise TeamError(f"Your role can't invite {role.value}s.", 403)
    existing = await session.scalar(
        select(Membership.user_id)
        .join(User, User.id == Membership.user_id)
        .where(Membership.business_id == ctx.business_id, func.lower(User.email) == email)
    )
    if existing is not None:
        raise TeamError(f"{email} is already in your team.")
    now = plans.now_utc()
    # Inviting the same address again replaces the earlier link.
    for old in (
        await session.execute(
            select(Invitation).where(
                *_pending(ctx.business_id, now),  # type: ignore[arg-type]
                Invitation.email == email,
            )
        )
    ).scalars():
        old.revoked_at = now
    await session.flush()
    await _check_seat(session, ctx.business, role)

    token = secrets.token_urlsafe(32)
    inv = Invitation(
        business_id=ctx.business_id,
        email=email,
        role=role.value,
        token_hash=hash_token(token),
        invited_by=ctx.user.id,
        expires_at=now + timedelta(days=INVITE_DAYS),
    )
    session.add(inv)
    await session.flush()
    audit.record(
        session,
        action="team.invited",
        entity_type="invitation",
        entity_id=inv.id,
        business_id=ctx.business_id,
        user_id=ctx.user.id,
        data={"role": role.value},  # no email: the audit log keeps no personal data
    )
    await session.commit()
    await session.refresh(inv)
    return NewInvite(inv, invite_url(token))


async def _get_invite(
    session: AsyncSession, ctx: BusinessContext, invite_id: uuid.UUID
) -> Invitation:
    inv = await session.scalar(
        select(Invitation).where(
            Invitation.id == invite_id, Invitation.business_id == ctx.business_id
        )
    )
    if inv is None or inv.accepted_at is not None or inv.revoked_at is not None:
        raise TeamError("Invitation not found.", 404)
    if not can_invite(ctx.role, MembershipRole(inv.role)):
        raise TeamError("Your role can't manage this invitation.", 403)
    return inv


async def revoke(session: AsyncSession, ctx: BusinessContext, invite_id: uuid.UUID) -> None:
    inv = await _get_invite(session, ctx, invite_id)
    inv.revoked_at = plans.now_utc()
    audit.record(
        session,
        action="team.invite_revoked",
        entity_type="invitation",
        entity_id=inv.id,
        business_id=ctx.business_id,
        user_id=ctx.user.id,
    )
    await session.commit()


async def new_link(session: AsyncSession, ctx: BusinessContext, invite_id: uuid.UUID) -> NewInvite:
    """A fresh link (and 7 more days) for a pending invitation; the old link stops working."""
    inv = await _get_invite(session, ctx, invite_id)
    token = secrets.token_urlsafe(32)
    inv.token_hash = hash_token(token)
    inv.expires_at = plans.now_utc() + timedelta(days=INVITE_DAYS)
    await session.commit()
    await session.refresh(inv)
    return NewInvite(inv, invite_url(token))


async def _get_member(
    session: AsyncSession, ctx: BusinessContext, user_id: uuid.UUID
) -> Membership:
    m = await session.scalar(
        select(Membership)
        .options(selectinload(Membership.user))
        .where(Membership.business_id == ctx.business_id, Membership.user_id == user_id)
    )
    if m is None:
        raise TeamError("Not in this team.", 404)
    return m


async def change_role(
    session: AsyncSession, ctx: BusinessContext, user_id: uuid.UUID, role: MembershipRole
) -> Membership:
    if ctx.role is not MembershipRole.owner:
        raise TeamError("Only the owner can change roles.", 403)
    m = await _get_member(session, ctx, user_id)
    if m.role is MembershipRole.owner or role is MembershipRole.owner:
        raise TeamError("The owner's role can't be changed here.", 422)
    if m.role not in SEAT_ROLES and role in SEAT_ROLES:
        await _check_seat(session, ctx.business, role)  # e.g. accountant -> staff
    old, m.role = m.role, role
    audit.record(
        session,
        action="team.role_changed",
        entity_type="membership",
        entity_id=user_id,
        business_id=ctx.business_id,
        user_id=ctx.user.id,
        data={"from": old.value, "to": role.value},
    )
    await session.commit()
    return m


async def remove(session: AsyncSession, ctx: BusinessContext, user_id: uuid.UUID) -> None:
    m = await _get_member(session, ctx, user_id)
    if user_id == ctx.user.id:
        raise TeamError("You can't remove yourself.", 422)
    if not can_remove(ctx.role, m.role):
        raise TeamError("Your role can't remove this person.", 403)
    await session.delete(m)
    audit.record(
        session,
        action="team.removed",
        entity_type="membership",
        entity_id=user_id,
        business_id=ctx.business_id,
        user_id=ctx.user.id,
        data={"role": m.role.value},
    )
    await session.commit()


# --- the invitee's side ---------------------------------------------------------------


@dataclass
class InviteInfo:
    invitation: Invitation
    business: Business
    invited_by: str | None
    state: str  # valid | expired | used | revoked


async def is_invited(session: AsyncSession, email: str) -> bool:
    """Does this address have an invitation it can still accept?"""
    found = await session.scalar(
        select(Invitation.id)
        .where(
            Invitation.email == email.strip().lower(),
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > plans.now_utc(),
        )
        .limit(1)
    )
    return found is not None


async def lookup(session: AsyncSession, token: str) -> InviteInfo | None:
    inv = await session.scalar(select(Invitation).where(Invitation.token_hash == hash_token(token)))
    if inv is None:
        return None
    business = await session.get(Business, inv.business_id)
    if business is None:
        return None
    inviter = await session.get(User, inv.invited_by) if inv.invited_by else None
    state = (
        "revoked"
        if inv.revoked_at
        else "used"
        if inv.accepted_at
        else "expired"
        if plans.aware(inv.expires_at) <= plans.now_utc()
        else "valid"
    )
    return InviteInfo(inv, business, inviter.name if inviter else None, state)


async def accept(session: AsyncSession, user: User, token: str) -> Membership:
    info = await lookup(session, token)
    if info is None:
        raise TeamError("This invitation link isn't valid.", 404)
    if info.state != "valid":
        raise TeamError(
            {
                "expired": "This invitation has expired. Ask for a new link.",
                "used": "This invitation has already been used.",
                "revoked": "This invitation was cancelled.",
            }[info.state],
            410,
        )
    inv = info.invitation
    if user.email.lower() != inv.email:
        raise TeamError(
            f"This invitation is for {inv.email}. Sign in with that email address to accept it.",
            403,
        )
    already = await session.scalar(
        select(Membership).where(
            Membership.business_id == inv.business_id, Membership.user_id == user.id
        )
    )
    if already is not None:
        raise TeamError("You're already in this team.")
    role = MembershipRole(inv.role)
    m = Membership(user_id=user.id, business_id=inv.business_id, role=role)
    session.add(m)
    inv.accepted_at = plans.now_utc()
    inv.accepted_by = user.id
    audit.record(
        session,
        action="team.joined",
        entity_type="membership",
        entity_id=user.id,
        business_id=inv.business_id,
        user_id=user.id,
        data={"role": role.value},
    )
    await session.commit()
    return m
