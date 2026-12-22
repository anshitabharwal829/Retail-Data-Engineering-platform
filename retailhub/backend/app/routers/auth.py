import logging

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_session
from app.models import User
from app.schemas.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    Message,
    RegisterRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserOut,
)
from app.services import rate_limit, security, sessions
from app.utils.time import utc_now

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
logger = logging.getLogger("uvicorn.error")

COOKIE = "refresh_token"
COOKIE_PATH = "/api/v1/auth"


async def find_by_email(session: AsyncSession, email: str) -> User | None:
    return await session.scalar(select(User).where(User.email == email.lower()))


async def start_session(response: Response, user: User) -> TokenResponse:
    response.set_cookie(
        COOKIE,
        await sessions.create_refresh_token(user.id),
        max_age=settings.refresh_token_days * 24 * 60 * 60,
        path=COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )
    return TokenResponse(
        access_token=security.create_access_token(user.id), user=UserOut.model_validate(user)
    )


@router.post("/register", status_code=201, response_model=TokenResponse)
async def register(
    body: RegisterRequest, request: Request, response: Response, session: AsyncSession = Depends(get_session)
):
    await rate_limit.hit(rate_limit.REGISTER_PER_IP, rate_limit.client_ip(request))
    # Role is never taken from the request: sign-ups are always customers
    user = User(
        email=body.email.lower(),
        password_hash=security.hash_password(body.password),
        first_name=body.first_name,
        last_name=body.last_name,
        is_verified=settings.dev_mode,  # mock email verification
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError:
        raise HTTPException(409, "An account with this email already exists") from None
    await session.refresh(user)
    return await start_session(response, user)


@router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest, request: Request, response: Response, session: AsyncSession = Depends(get_session)
):
    await rate_limit.hit(rate_limit.LOGIN_PER_IP, rate_limit.client_ip(request))
    await rate_limit.check(rate_limit.LOGIN_FAILURES, body.email)  # checked before the password
    user = await find_by_email(session, body.email)
    valid = security.verify_password(body.password, user.password_hash if user else None)
    if user is None or not valid or not user.is_active:  # valid implies a user was found
        await rate_limit.hit(rate_limit.LOGIN_FAILURES, body.email)
        raise HTTPException(401, "Wrong email or password")
    await rate_limit.reset(rate_limit.LOGIN_FAILURES, body.email)
    user.last_login_at = utc_now()
    await session.commit()
    await session.refresh(user)
    return await start_session(response, user)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    response: Response,
    refresh_token: str | None = Cookie(default=None),
    session: AsyncSession = Depends(get_session),
):
    user_id = await sessions.consume_refresh_token(refresh_token) if refresh_token else None
    user = await session.get(User, user_id) if user_id else None
    if user is None or not user.is_active:
        raise HTTPException(401, "Session expired, please log in again")
    return await start_session(response, user)


@router.post("/logout", status_code=204)
async def logout(response: Response, refresh_token: str | None = Cookie(default=None)):
    if refresh_token:
        await sessions.consume_refresh_token(refresh_token)
    response.delete_cookie(COOKIE, path=COOKIE_PATH)


@router.post("/forgot-password", response_model=Message)
async def forgot_password(
    body: ForgotPasswordRequest, request: Request, session: AsyncSession = Depends(get_session)
):
    await rate_limit.hit(rate_limit.FORGOT_PER_IP, rate_limit.client_ip(request))
    user = await find_by_email(session, body.email)
    if user and user.is_active:
        token = await sessions.create_reset_token(user.id)
        if settings.dev_mode:  # mock email: the "message" goes to the server log
            logger.info("Password reset for user %s: /reset-password?token=%s", user.id, token)
    # Same answer either way, so this cannot be used to discover accounts
    return Message(message="If that account exists, a reset link has been sent.")


@router.post("/reset-password", response_model=Message)
async def reset_password(
    body: ResetPasswordRequest, session: AsyncSession = Depends(get_session)
):
    user_id = await sessions.consume_reset_token(body.token)
    user = await session.get(User, user_id) if user_id else None
    if user is None:
        raise HTTPException(400, "This reset link is invalid or has expired")
    user.password_hash = security.hash_password(body.password)
    await session.commit()
    await sessions.revoke_all(user.id)
    return Message(message="Password changed. Please log in.")
