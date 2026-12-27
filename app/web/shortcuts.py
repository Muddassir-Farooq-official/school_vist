"""My shortcuts (as in vist_lms): pages a person starred with the star next to a page's title, kept on their account so
they follow them to every device, at the top of the menu."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.core.db import get_db
from app.core.deps import ready_user
from app.core.errors import ValidationFailed
from app.web.nav import menu_for

router = APIRouter(prefix="/api/v1/nav", tags=["menu"])
MAX = 12


class ShortcutsIn(BaseModel):
    slugs: list[str] = Field(default_factory=list, max_length=MAX + 1)


@router.get("/shortcuts", summary="My shortcuts")
async def get_shortcuts(user: User = Depends(ready_user)) -> dict:
    have = {m["slug"] for m in menu_for(user.role_codes)}
    return {"slugs": [s for s in (user.shortcuts or []) if s in have], "max": MAX}


@router.put("/shortcuts", summary="Change my shortcuts")
async def put_shortcuts(body: ShortcutsIn, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    have = {m["slug"] for m in menu_for(user.role_codes)}
    slugs = list(dict.fromkeys(s for s in body.slugs if s in have))
    if len(slugs) > MAX:
        raise ValidationFailed(f"You can keep {MAX} shortcuts. Remove one first.")
    me = await db.get(User, user.id)
    assert me is not None
    me.shortcuts = slugs
    return {"slugs": slugs, "max": MAX}
