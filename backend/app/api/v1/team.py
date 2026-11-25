import uuid

from fastapi import APIRouter, HTTPException, status

from app.core.deps import CurrentBusiness, CurrentUser, SessionDep
from app.models import Invitation, MembershipRole
from app.schemas.team import (
    AcceptOut,
    InviteIn,
    InviteInfoOut,
    InviteOut,
    MemberOut,
    NewInviteOut,
    RoleIn,
    TeamOut,
)
from app.services import plans
from app.services import team as svc

router = APIRouter(tags=["team"])


def _err(exc: svc.TeamError) -> HTTPException:
    return HTTPException(exc.status_code, exc.message)


def _invite_out(inv: Invitation) -> InviteOut:
    return InviteOut(
        id=inv.id,
        email=inv.email,
        role=inv.role,
        expires_at=inv.expires_at,
        created_at=inv.created_at,
    )


def _new_out(new: svc.NewInvite) -> NewInviteOut:
    return NewInviteOut(**_invite_out(new.invitation).model_dump(), url=new.url)


@router.get("/team", response_model=TeamOut)
async def get_team(ctx: CurrentBusiness, session: SessionDep) -> TeamOut:
    members = await svc.members(session, ctx.business_id)
    return TeamOut(
        members=[
            MemberOut(
                user_id=m.user_id,
                name=m.user.name,
                email=m.user.email,
                role=m.role,
                joined_at=m.created_at,
                is_you=m.user_id == ctx.user.id,
            )
            for m in members
        ],
        invites=[_invite_out(i) for i in await svc.pending_invites(session, ctx.business_id)],
        seats=plans.effective_plan(ctx.business).seats,
        seats_used=await svc.seats_used(session, ctx.business_id),
    )


@router.post("/team/invites", response_model=NewInviteOut, status_code=status.HTTP_201_CREATED)
async def invite(data: InviteIn, ctx: CurrentBusiness, session: SessionDep) -> NewInviteOut:
    try:
        return _new_out(await svc.invite(session, ctx, data.email, MembershipRole(data.role)))
    except svc.TeamError as exc:
        raise _err(exc) from None


@router.post("/team/invites/{invite_id}/link", response_model=NewInviteOut)
async def new_link(invite_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> NewInviteOut:
    try:
        return _new_out(await svc.new_link(session, ctx, invite_id))
    except svc.TeamError as exc:
        raise _err(exc) from None


@router.delete("/team/invites/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke(invite_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> None:
    try:
        await svc.revoke(session, ctx, invite_id)
    except svc.TeamError as exc:
        raise _err(exc) from None


@router.patch("/team/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def change_role(
    user_id: uuid.UUID, data: RoleIn, ctx: CurrentBusiness, session: SessionDep
) -> None:
    try:
        await svc.change_role(session, ctx, user_id, MembershipRole(data.role))
    except svc.TeamError as exc:
        raise _err(exc) from None


@router.delete("/team/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove(user_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> None:
    try:
        await svc.remove(session, ctx, user_id)
    except svc.TeamError as exc:
        raise _err(exc) from None


# --- the invitee (signed in or not) ----------------------------------------------------


@router.get("/invites/{token}", response_model=InviteInfoOut)
async def invite_info(token: str, session: SessionDep) -> InviteInfoOut:
    """Public: what this link is for, so the page can say "Join Mokoena Plumbing"."""
    info = await svc.lookup(session, token)
    if info is None:
        raise HTTPException(404, "This invitation link isn't valid.")
    return InviteInfoOut(
        business_name=info.business.trading_name or info.business.name,
        invited_by=info.invited_by,
        email=info.invitation.email,
        role=info.invitation.role,
        state=info.state,
    )


@router.post("/invites/{token}/accept", response_model=AcceptOut)
async def accept(token: str, user: CurrentUser, session: SessionDep) -> AcceptOut:
    try:
        m = await svc.accept(session, user, token)
    except svc.TeamError as exc:
        raise _err(exc) from None
    return AcceptOut(business_id=m.business_id)
