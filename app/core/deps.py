"""Who is signed in, and what they may do."""
from __future__ import annotations

import uuid

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.core.db import get_db
from app.core.errors import NotAllowed, NotSignedIn
from app.core.security import COOKIE, read_token


async def optional_user(request: Request, db: AsyncSession = Depends(get_db)) -> User | None:
    data = read_token(request.cookies.get(COOKIE, ""))
    if not data:
        return None
    try:
        user = await db.get(User, uuid.UUID(data["sub"]))
    except (KeyError, ValueError):
        return None
    if user is None or not user.is_active or data.get("ver") != user.token_version:
        return None
    return user


async def current_user(user: User | None = Depends(optional_user)) -> User:
    if user is None:
        raise NotSignedIn("Please sign in.")
    return user


async def ready_user(user: User = Depends(current_user)) -> User:
    """Signed in and past the first-time password change."""
    if user.must_change_password:
        raise NotAllowed("Choose a new password first.", details={"must_change_password": True})
    return user


def require(*roles: str):
    async def check(user: User = Depends(ready_user)) -> User:
        if not set(roles) & set(user.role_codes):
            raise NotAllowed("You don't have access to this.")
        return user

    return check
