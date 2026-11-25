import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr

from app.models.business import MembershipRole

InvitableRole = Literal["admin", "staff", "accountant"]


class MemberOut(BaseModel):
    user_id: uuid.UUID
    name: str | None
    email: str
    role: MembershipRole
    joined_at: datetime
    is_you: bool


class InviteOut(BaseModel):
    id: uuid.UUID
    email: str
    role: str
    expires_at: datetime
    created_at: datetime


class NewInviteOut(InviteOut):
    url: str  # shown once: share it on WhatsApp or email


class TeamOut(BaseModel):
    members: list[MemberOut]
    invites: list[InviteOut]
    seats: int
    seats_used: int


class InviteIn(BaseModel):
    email: EmailStr
    role: InvitableRole = "staff"


class RoleIn(BaseModel):
    role: InvitableRole


class InviteInfoOut(BaseModel):
    business_name: str
    invited_by: str | None
    email: str
    role: str
    state: Literal["valid", "expired", "used", "revoked"]


class AcceptOut(BaseModel):
    business_id: uuid.UUID
