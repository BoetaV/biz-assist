from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, verify_password
from app.models import User
from app.schemas.auth import RegisterIn
from app.services import audit


class EmailTakenError(Exception):
    pass


async def register_user(session: AsyncSession, data: RegisterIn) -> User:
    user = User(email=data.email, name=data.name, password_hash=hash_password(data.password))
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise EmailTakenError from exc
    audit.record(
        session, action="user.registered", entity_type="user", entity_id=user.id, user_id=user.id
    )
    await session.commit()
    return user


async def authenticate(session: AsyncSession, email: str, password: str) -> User | None:
    user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if not verify_password(password, user.password_hash if user else None):
        return None
    return user
