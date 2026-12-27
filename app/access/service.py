"""What a person may do beyond their built-in roles (11.8): their custom roles' areas, then their own access."""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.areas import AREAS, SAFE, areas_of, clean_levels
from app.access.models import OfficeRole, OfficeRoleMember, PersonAccess
from app.auth.models import Role, User

RANK = {"view": 1, "change": 2}


async def areas_for(db: AsyncSession, user_id: uuid.UUID, *, today: date | None = None) -> dict[str, dict]:
    """{area: {"level": view|change, "from": ["Fee clerk", "own"]}} for one person (not their built-in roles)."""
    out: dict[str, dict] = {}
    rows = (await db.execute(select(OfficeRole).join(OfficeRoleMember, OfficeRoleMember.role_id == OfficeRole.id)
                             .where(OfficeRoleMember.user_id == user_id))).scalars().all()
    for r in rows:
        for area, lvl in clean_levels(r.areas).items():
            cur = out.get(area)
            if cur is None or RANK[lvl] > RANK[cur["level"]]:
                out[area] = {"level": lvl, "from": [r.name] + (cur["from"] if cur else [])}
            else:
                cur["from"].append(r.name)
    day = today or date.today()
    for pa in (await db.execute(select(PersonAccess).where(PersonAccess.user_id == user_id))).scalars():
        if pa.area not in AREAS or (pa.until and pa.until < day):
            continue
        if pa.level == "none":
            out.pop(pa.area, None)
        elif pa.level in RANK:
            lvl = "view" if AREAS[pa.area].get("view_only") else pa.level
            out[pa.area] = {"level": lvl, "from": ["own" + (f" until {pa.until.isoformat()}" if pa.until else "")]}
    return out


async def apply_to_request(db: AsyncSession, user: User, path: str, method: str) -> None:
    """On the pages of an area the person was given, they act as the role that does that work (View: reading only)."""
    if Role.ADMIN in user.base_role_codes:
        return
    held = await areas_for(db, user.id)
    user.areas = {k: v["level"] for k, v in held.items()}            # type: ignore[attr-defined]
    for area in areas_of(path):
        lvl = user.areas.get(area)                                    # type: ignore[attr-defined]
        if not lvl:
            continue
        if lvl == "change" or method in SAFE:
            user.extra_roles = (AREAS[area]["acts_as"],)              # type: ignore[attr-defined]
        else:
            user.view_only_area = AREAS[area]["label"]                # type: ignore[attr-defined]
        return
