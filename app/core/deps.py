"""Who is signed in, and what they may do."""
from __future__ import annotations

import uuid

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.core.db import get_db
from app.core.errors import NotAllowed, NotSignedIn
from app.core.security import COOKIE, VIEW_COOKIE, read_token


async def optional_user(request: Request, db: AsyncSession = Depends(get_db)) -> User | None:
    """The signed-in person, with what Access control gave them on this page (app/access/service.py)."""
    user = await _who(request, db)
    if user is not None and getattr(user, "areas", None) is None:
        from app.access.service import apply_to_request

        await apply_to_request(db, user, request.url.path, request.method)
    return user


async def _who(request: Request, db: AsyncSession) -> User | None:
    """The signed-in person; while a school admin is viewing someone ("View as"), that person, read-only, with
    `viewing_by` set to the admin (main.py refuses every change while the view cookie is there)."""
    real = await session_user(request, db)
    if real is None:
        return None
    view = read_token(request.cookies.get(VIEW_COOKIE, ""))
    if not view or view.get("kind") != "view" or view.get("va") != str(real.id) or view.get("va_ver") != real.token_version or "ADMIN" not in real.base_role_codes:
        return real
    try:
        seen = await db.get(User, uuid.UUID(view["sub"]))
    except (KeyError, ValueError):
        return real
    if seen is None or not seen.is_active or "ADMIN" in seen.base_role_codes:
        return real
    seen.viewing_by = real          # type: ignore[attr-defined]
    return seen


async def session_user(request: Request, db: AsyncSession) -> User | None:
    """Who signed in with this browser (never the person being viewed)."""
    data = read_token(request.cookies.get(COOKIE, ""))
    if not data or data.get("kind") != "session":
        return None
    try:
        user = await db.get(User, uuid.UUID(data["sub"]))
    except (KeyError, ValueError):
        return None
    if user is None or not user.is_active or data.get("ver") != user.token_version:
        return None
    if user.two_factor_on and not data.get("mfa"):          # a session made before two-step was turned on
        return None
    return user


async def current_user(user: User | None = Depends(optional_user)) -> User:
    if user is None:
        raise NotSignedIn("Please sign in.")
    return user


async def ready_user(user: User = Depends(current_user)) -> User:
    """Signed in, past the first-time password change and, for a school admin, with two-step sign-in on."""
    if getattr(user, "viewing_by", None) is not None:
        return user                                         # a view: the person's own first-time steps do not apply
    if user.must_change_password:
        raise NotAllowed("Choose a new password first.", details={"must_change_password": True})
    if user.needs_two_factor and not user.two_factor_on:
        raise NotAllowed("Turn on two-step sign-in first.", details={"two_factor_setup": True})
    return user


def require(*roles: str):
    async def check(user: User = Depends(ready_user)) -> User:
        if not set(roles) & set(user.role_codes):
            area = getattr(user, "view_only_area", None)
            raise NotAllowed(f"You can only view {area}: changing it needs Change access." if area else "You don't have access to this.")
        return user

    return check
