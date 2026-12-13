import jwt
from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.deps import CurrentUser, SessionDep
from app.core.security import (
    REFRESH_COOKIE,
    clear_auth_cookies,
    decode_claims,
    set_auth_cookies,
)
from app.models import User
from app.schemas.auth import (
    ChangePasswordIn,
    ForgotPasswordIn,
    LoginIn,
    MeOut,
    RegisterIn,
    ResetPasswordIn,
    UserOut,
)
from app.services import auth as auth_service
from app.services import passwords
from app.services.business import list_user_businesses
from app.services.team import is_invited

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/signups")
async def signups() -> dict[str, bool]:
    return {"open": get_settings().signups_open}


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(data: RegisterIn, response: Response, session: SessionDep) -> User:
    if not get_settings().signups_open and not await is_invited(session, data.email):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Biz-Assist isn't open for new accounts yet."
        )
    try:
        user = await auth_service.register_user(session, data)
    except auth_service.EmailTakenError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An account with this email already exists"
        ) from None
    set_auth_cookies(response, user.id, user.session_version)
    return user


@router.post("/login", response_model=UserOut)
async def login(data: LoginIn, response: Response, session: SessionDep) -> User:
    user = await auth_service.authenticate(session, data.email, data.password)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    set_auth_cookies(response, user.id, user.session_version)
    return user


def _session_expired() -> JSONResponse:
    # Returned rather than raised: cookies set on an injected Response are dropped when an
    # HTTPException is raised, and we must clear the session hint or the frontend loops.
    resp = JSONResponse({"detail": "Session expired"}, status_code=status.HTTP_401_UNAUTHORIZED)
    clear_auth_cookies(resp)
    return resp


@router.post("/refresh", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
async def refresh(request: Request, response: Response, session: SessionDep) -> Response | None:
    token = request.cookies.get(REFRESH_COOKIE)
    if not token:
        return _session_expired()
    try:
        user_id, version = decode_claims(token, "refresh")
    except jwt.InvalidTokenError:
        return _session_expired()
    user = await session.get(User, user_id)
    if user is None or version != user.session_version:
        return _session_expired()
    set_auth_cookies(response, user.id, user.session_version)
    return None


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response) -> None:
    clear_auth_cookies(response)


@router.get("/me", response_model=MeOut)
async def me(user: CurrentUser, session: SessionDep) -> MeOut:
    return MeOut(
        user=UserOut.model_validate(user),
        businesses=await list_user_businesses(session, user),
    )


@router.post("/forgot-password", status_code=status.HTTP_202_ACCEPTED)
async def forgot_password(data: ForgotPasswordIn, session: SessionDep) -> dict[str, str]:
    """Always the same answer, whether or not the email has an account."""
    await passwords.request_reset(session, data.email)
    return {"detail": "If that email has an account, a reset link is on its way."}


@router.post("/reset-password", response_model=UserOut)
async def reset_password(data: ResetPasswordIn, response: Response, session: SessionDep) -> User:
    try:
        user = await passwords.reset_password(session, data.token, data.password)
    except passwords.PasswordError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    set_auth_cookies(
        response, user.id, user.session_version
    )  # signed straight in; every other session is signed out
    return user


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    data: ChangePasswordIn, user: CurrentUser, response: Response, session: SessionDep
) -> None:
    try:
        await passwords.change_password(session, user, data.current_password, data.new_password)
    except passwords.PasswordError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    set_auth_cookies(
        response, user.id, user.session_version
    )  # this device stays signed in; others are signed out
