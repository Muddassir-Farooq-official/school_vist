"""Sign in (with a second step for school admins), sign out, who am I, change my password, set up two-step sign-in."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record, record_now
from app.auth import totp
from app.auth.models import Role, TwoFactor, User
from app.auth.usernames import normalize
from app.core import ratelimit
from app.core.config import settings
from app.core.db import get_db
from app.core.deps import current_user
from app.core.errors import Conflict, NotSignedIn, TooMany, ValidationFailed
from app.core.security import (COOKIE, PENDING_COOKIE, hash_password, make_pending_token, make_token, needs_rehash, password_problem,
                               read_token, verify_password)

router = APIRouter(prefix="/api/v1/auth", tags=["sign-in"])


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=200)


class CodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=12)


class PasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=1, max_length=200)


def me_of(user: User) -> dict:
    return {"id": str(user.id), "username": user.username, "full_name": user.full_name, "roles": user.role_codes,
            "role_labels": [Role.LABELS.get(r, r) for r in user.role_codes], "must_change_password": user.must_change_password,
            "two_factor_on": user.two_factor_on, "two_factor_setup_required": user.needs_two_factor and not user.two_factor_on}


def _secure() -> dict:
    return {"httponly": True, "secure": settings.cookie_secure, "samesite": "lax", "path": "/"}


def _session(response: Response, user: User, *, two_step: bool) -> None:
    response.set_cookie(COOKIE, make_token(user.id, user.token_version, two_step=two_step), max_age=settings.session_hours * 3600, **_secure())
    response.delete_cookie(PENDING_COOKIE, path="/")


def _ip(request: Request) -> str:
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "unknown")


@router.post("/login", summary="Sign in with a username (employee code, mobile number or admission no.) and password")
async def login(body: LoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)) -> dict:
    username = normalize(body.username)
    if not await ratelimit.hit(f"login:ip:{_ip(request)}", settings.login_per_minute, 60) or \
            not await ratelimit.hit(f"login:user:{username}", settings.login_per_username_per_hour, 3600):
        await record_now("auth.sign_in_failed", actor_name=username[:40], summary=f"Too many tries for '{username[:40]}'",
                         details={"why": "too many tries"}, request=request)
        raise TooMany("Too many tries. Wait a few minutes and try again.")
    user = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        why = "no such username" if user is None else ("account switched off" if not user.is_active else "wrong password")
        await record_now("auth.sign_in_failed", actor=user, actor_name=user.full_name if user else username[:40],
                         summary=f"Sign-in failed for '{username[:40]}': {why}", details={"why": why, "username": username[:40]}, request=request)
        raise NotSignedIn("That username and password don't match.")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    if user.two_factor_on:
        response.set_cookie(PENDING_COOKIE, make_pending_token(user.id, user.token_version), max_age=300, **_secure())
        return {"two_factor_required": True}
    user.last_login_at = datetime.now(timezone.utc)
    await ratelimit.clear(f"login:user:{username}")
    _session(response, user, two_step=False)
    await record(db, "auth.sign_in", actor=user, entity_type="user", entity_id=str(user.id), request=request)
    return me_of(user)


@router.post("/two-factor/verify", summary="The second step: the 6-digit code from the authenticator app")
async def verify(body: CodeIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)) -> dict:
    data = read_token(request.cookies.get(PENDING_COOKIE, ""))
    if not data or data.get("kind") != "two_step":
        raise NotSignedIn("Sign in again: the time for the code ran out.")
    user = await db.get(User, uuid.UUID(data["sub"]))
    if user is None or not user.is_active or user.token_version != data.get("ver") or not user.two_factor_on:
        raise NotSignedIn("Sign in again.")
    if not await ratelimit.hit(f"login:code:{user.id}", 5, 300):
        raise TooMany("Too many wrong codes. Wait 5 minutes and sign in again.")
    step = totp.check(totp.unseal(user.two_factor.secret_sealed), body.code, last_step=user.two_factor.last_step)
    if step is None:
        await record_now("auth.two_factor_failed", actor=user, entity_type="user", entity_id=str(user.id), request=request)
        raise ValidationFailed("That code is not right. Use the newest code in your authenticator app.")
    user.two_factor.last_step = step
    user.last_login_at = datetime.now(timezone.utc)
    await ratelimit.clear(f"login:user:{user.username}")
    _session(response, user, two_step=True)
    await record(db, "auth.sign_in", actor=user, entity_type="user", entity_id=str(user.id), summary="Signed in (with two-step code)", request=request)
    return me_of(user)


@router.post("/logout", status_code=204, summary="Sign out of this browser")
async def logout(request: Request, response: Response, db: AsyncSession = Depends(get_db)) -> None:
    from app.core.deps import session_user
    from app.core.security import VIEW_COOKIE

    user = await session_user(request, db)          # the person who signed in, even while viewing someone
    if user is not None:
        await record(db, "auth.sign_out", actor=user, entity_type="user", entity_id=str(user.id), request=request)
    response.delete_cookie(COOKIE, path="/")
    response.delete_cookie(VIEW_COOKIE, path="/")
    response.delete_cookie(PENDING_COOKIE, path="/")


@router.get("/me", summary="The signed-in person")
async def me(user: User = Depends(current_user)) -> dict:
    return me_of(user)


@router.post("/change-password", summary="Change my password (signs every other browser out)")
async def change_password(body: PasswordIn, request: Request, response: Response, user: User = Depends(current_user),
                          db: AsyncSession = Depends(get_db)) -> dict:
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
    _session(response, user, two_step=user.two_factor_on)
    await record(db, "auth.password_changed", actor=user, entity_type="user", entity_id=str(user.id), request=request)
    return me_of(user)


@router.post("/two-factor/setup", summary="Start setting up two-step sign-in: the QR code and the key to type")
async def setup(user: User = Depends(current_user), db: AsyncSession = Depends(get_db)) -> dict:
    if user.must_change_password:
        raise ValidationFailed("Choose your own password first.")
    if user.two_factor_on:
        raise Conflict("Two-step sign-in is already on.")
    secret = totp.new_secret()
    if user.two_factor is None:
        user.two_factor = TwoFactor(user_id=user.id, secret_sealed=totp.seal(secret))
    else:
        user.two_factor.secret_sealed, user.two_factor.last_step = totp.seal(secret), None
    link = totp.uri(secret, user.username, settings.institute_name)
    return {"secret": " ".join(secret[i:i + 4] for i in range(0, len(secret), 4)), "uri": link, "qr_svg": totp.qr_svg(link)}


@router.post("/two-factor/enable", summary="Finish setting up: the first code from the app (signs other browsers out)")
async def enable(body: CodeIn, request: Request, response: Response, user: User = Depends(current_user),
                 db: AsyncSession = Depends(get_db)) -> dict:
    if user.two_factor_on:
        raise Conflict("Two-step sign-in is already on.")
    if user.two_factor is None:
        raise ValidationFailed("Start again: scan the QR code first.")
    step = totp.check(totp.unseal(user.two_factor.secret_sealed), body.code)
    if step is None:
        raise ValidationFailed("That code is not right. Check the phone's time is set automatically, and type the newest code.")
    user.two_factor.enabled_at, user.two_factor.last_step = datetime.now(timezone.utc), step
    user.token_version += 1
    _session(response, user, two_step=True)
    await record(db, "auth.two_factor_on", actor=user, entity_type="user", entity_id=str(user.id), request=request)
    return me_of(user)
