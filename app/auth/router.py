"""Sign in, sign out, who am I, change my password."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import Role, User
from app.auth.usernames import normalize
from app.core import ratelimit
from app.core.config import settings
from app.core.db import get_db
from app.core.deps import current_user
from app.core.errors import NotSignedIn, TooMany, ValidationFailed
from app.core.security import COOKIE, hash_password, make_token, needs_rehash, password_problem, verify_password

router = APIRouter(prefix="/api/v1/auth", tags=["sign-in"])


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=200)


class PasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=1, max_length=200)


def me_of(user: User) -> dict:
    return {"id": str(user.id), "username": user.username, "full_name": user.full_name, "roles": user.role_codes,
            "role_labels": [Role.LABELS.get(r, r) for r in user.role_codes], "must_change_password": user.must_change_password}


def _set_cookie(response: Response, user: User) -> None:
    response.set_cookie(COOKIE, make_token(user.id, user.token_version), httponly=True, secure=settings.cookie_secure, samesite="lax",
                        max_age=settings.session_hours * 3600, path="/")


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/login", summary="Sign in with a username (employee code, mobile number or admission no.) and password")
async def login(body: LoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)) -> dict:
    username = normalize(body.username)
    if not await ratelimit.hit(f"login:ip:{_ip(request)}", settings.login_per_minute, 60) or \
            not await ratelimit.hit(f"login:user:{username}", settings.login_per_username_per_hour, 3600):
        raise TooMany("Too many tries. Wait a few minutes and try again.")
    user = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise NotSignedIn("That username and password don't match.")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    user.last_login_at = datetime.now(timezone.utc)
    await ratelimit.clear(f"login:user:{username}")
    _set_cookie(response, user)
    return me_of(user)


@router.post("/logout", status_code=204, summary="Sign out of this browser")
async def logout(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/")


@router.get("/me", summary="The signed-in person")
async def me(user: User = Depends(current_user)) -> dict:
    return me_of(user)


@router.post("/change-password", summary="Change my password (signs every other browser out)")
async def change_password(body: PasswordIn, response: Response, user: User = Depends(current_user)) -> dict:
    if not verify_password(body.current_password, user.password_hash):
        raise ValidationFailed("Your current password is not right.")
    problem = password_problem(body.new_password, username=user.username)
    if problem:
        raise ValidationFailed(problem)
    if verify_password(body.new_password, user.password_hash):
        raise ValidationFailed("Choose a password different from the current one.")
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    user.token_version += 1
    _set_cookie(response, user)
    return me_of(user)
