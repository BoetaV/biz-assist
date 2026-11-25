import jwt
from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

from app.core.deps import CurrentUser, SessionDep
from app.core.security import (
    REFRESH_COOKIE,
    clear_auth_cookies,
    decode_token,
    set_auth_cookies,
)
from app.models import User
from app.schemas.auth import LoginIn, MeOut, RegisterIn, UserOut
from app.services import auth as auth_service
from app.services.business import list_user_businesses

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(data: RegisterIn, response: Response, session: SessionDep) -> User:
    try:
        user = await auth_service.register_user(session, data)
    except auth_service.EmailTakenError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An account with this email already exists"
        ) from None
    set_auth_cookies(response, user.id)
    return user


@router.post("/login", response_model=UserOut)
async def login(data: LoginIn, response: Response, session: SessionDep) -> User:
    user = await auth_service.authenticate(session, data.email, data.password)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    set_auth_cookies(response, user.id)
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
        user_id = decode_token(token, "refresh")
    except jwt.InvalidTokenError:
        return _session_expired()
    if await session.get(User, user_id) is None:
        return _session_expired()
    set_auth_cookies(response, user_id)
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
