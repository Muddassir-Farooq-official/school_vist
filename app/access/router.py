"""Access control over /api/v1/access (11.8), as vist_lms's: custom office roles, one person's own access, who can do
what, and every change with undo. School admins change it; the rules below are kept here, not only on the screen:
- the built-in roles are not edited here (School admin always has everything; Access control and View as stay with it)
- nobody changes their own access, and a school admin's access is never changed here
- every change is kept with what it was before, and can be undone
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.areas import AREAS, LEVELS, TEMPLATES, clean_levels
from app.access.models import AccessChange, OfficeRole, OfficeRoleMember, PersonAccess
from app.access.service import areas_for
from app.audit.service import record
from app.auth.models import Role, User, UserRole
from app.core.db import get_db
from app.core.deps import require
from app.core.errors import Conflict, NotAllowed, NotFound, ValidationFailed
from app.students import service as sv
from app.web.nav import ITEMS

router = APIRouter(prefix="/api/v1/access", tags=["access control"])
admin = require(Role.ADMIN)
STAFF_ROLES = (Role.ADMIN, Role.PRINCIPAL, Role.ACCOUNTS, Role.TEACHER)


def _levels_text(areas: dict) -> str:
    return ", ".join(f"{AREAS[k]['label']} ({'change' if v == 'change' else 'view'})" for k, v in areas.items()) or "nothing"


async def _log(db: AsyncSession, user: User, request: Request, kind: str, target: str, before: dict, after: dict, summary: str) -> None:
    db.add(AccessChange(actor_id=user.id, kind=kind, target=target, before=before, after=after, summary=summary))
    await record(db, f"access.{kind}", actor=user, entity_type="access", entity_id=target, request=request, summary=summary)


def _builtin_areas(role: str) -> list[str]:
    """The areas a built-in role reaches through its menu (for Who can…)."""
    from app.access.areas import area_of

    if role == Role.ADMIN:
        return list(AREAS)
    if role not in (Role.PRINCIPAL, Role.ACCOUNTS):
        return []                                            # a teacher's pages are their own classes only
    return sorted({a for it in ITEMS if role in it["roles"] and (a := area_of(it["href"]))})


# ------------------------------------------------------------------ the page's lists
@router.get("", summary="The areas, the built-in and custom roles, and the ready-made roles to start from")
async def overview(db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    roles = (await db.execute(select(OfficeRole).order_by(OfficeRole.name))).scalars().all()
    counts: dict = {}
    for m in (await db.execute(select(OfficeRoleMember))).scalars():
        counts[m.role_id] = counts.get(m.role_id, 0) + 1
    built = {}
    for r in STAFF_ROLES:
        n = (await db.execute(select(UserRole).join(User, User.id == UserRole.user_id).where(UserRole.role == r, User.is_active))).scalars().all()
        built[r] = len(n)
    return {"areas": [{"key": k, "label": a["label"], "hint": a["hint"], "view_only": bool(a.get("view_only"))} for k, a in AREAS.items()],
            "builtin": [{"code": r, "name": Role.LABELS[r], "people": built[r], "areas": _builtin_areas(r)} for r in STAFF_ROLES],
            "roles": [{"id": str(r.id), "name": r.name, "description": r.description, "areas": clean_levels(r.areas), "people": counts.get(r.id, 0)} for r in roles],
            "templates": TEMPLATES}


# ------------------------------------------------------------------ custom roles
class RoleIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    description: str = Field(default="", max_length=200)
    areas: dict[str, str] = Field(default_factory=dict)


def _check_areas(areas: dict) -> dict:
    bad = [k for k, v in areas.items() if k not in AREAS or v not in LEVELS]
    if bad:
        raise ValidationFailed("Choose View or Change for each area.")
    return clean_levels(areas)


@router.post("/roles", status_code=201, summary="Make a custom role")
async def add_role(body: RoleIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    name = sv.clean(body.name)
    if name.lower() in {v.lower() for v in Role.LABELS.values()}:
        raise ValidationFailed("That is a built-in role's name. Choose another, e.g. Fee clerk.")
    if (await db.execute(select(OfficeRole).where(OfficeRole.name.ilike(name)))).first():
        raise Conflict("There is a role with that name already.")
    areas = _check_areas(body.areas)
    r = OfficeRole(name=name, description=sv.clean(body.description), areas=areas)
    db.add(r)
    await db.flush()
    await _log(db, user, request, "role", str(r.id), {}, {"name": name, "description": r.description, "areas": areas}, f"New role {name}: {_levels_text(areas)}")
    return {"id": str(r.id)}


@router.put("/roles/{role_id}", summary="Change a custom role: its name, what it is for, and its areas (works at once)")
async def change_role(role_id: uuid.UUID, body: RoleIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    r = await db.get(OfficeRole, role_id)
    if r is None:
        raise NotFound("That role is not there.")
    name = sv.clean(body.name)
    clash = (await db.execute(select(OfficeRole).where(OfficeRole.name.ilike(name), OfficeRole.id != r.id))).first()
    if clash:
        raise Conflict("There is a role with that name already.")
    before = {"name": r.name, "description": r.description, "areas": clean_levels(r.areas)}
    areas = _check_areas(body.areas)
    r.name, r.description, r.areas = name, sv.clean(body.description), areas
    after = {"name": r.name, "description": r.description, "areas": areas}
    if before != after:
        await _log(db, user, request, "role", str(r.id), before, after, f"Role {name}: {_levels_text(areas)}")
    return {"ok": True}


@router.delete("/roles/{role_id}", summary="Remove a custom role (its people lose what it gave them)")
async def remove_role(role_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    r = await db.get(OfficeRole, role_id)
    if r is None:
        raise NotFound("That role is not there.")
    members = [str(m.user_id) for m in (await db.execute(select(OfficeRoleMember).where(OfficeRoleMember.role_id == r.id))).scalars()]
    await _log(db, user, request, "role", str(r.id), {"name": r.name, "description": r.description, "areas": clean_levels(r.areas), "members": members}, {"removed": True},
               f"Role {r.name} removed ({len(members)} people had it)")
    await db.delete(r)
    return {"ok": True}


@router.get("/roles/{role_id}/members", summary="The people who have this role")
async def members(role_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    rows = (await db.execute(select(User).join(OfficeRoleMember, OfficeRoleMember.user_id == User.id).where(OfficeRoleMember.role_id == role_id)
                             .order_by(User.full_name))).scalars().all()
    return {"items": [{"id": str(u.id), "name": u.full_name, "code": u.username} for u in rows]}


async def set_members_of(db: AsyncSession, user_id: uuid.UUID, role_ids: list[uuid.UUID]) -> tuple[list[str], list[str]]:
    """A person's custom roles (used by Employees too). Returns (before, after) role names."""
    names = {r.id: r.name for r in (await db.execute(select(OfficeRole))).scalars()}
    if any(i not in names for i in role_ids):
        raise ValidationFailed("That custom role is not there.")
    before = [names[m.role_id] for m in (await db.execute(select(OfficeRoleMember).where(OfficeRoleMember.user_id == user_id))).scalars()]
    await db.execute(delete(OfficeRoleMember).where(OfficeRoleMember.user_id == user_id))
    for i in dict.fromkeys(role_ids):
        db.add(OfficeRoleMember(role_id=i, user_id=user_id))
    return sorted(before), sorted(names[i] for i in set(role_ids))


# ------------------------------------------------------------------ people
async def _staff_person(db: AsyncSession, uid: uuid.UUID, me: User) -> User:
    u = await db.get(User, uid)
    if u is None:
        raise NotFound("That person is not there.")
    if u.id == me.id:
        raise NotAllowed("Nobody changes their own access.")
    if Role.ADMIN in u.base_role_codes:
        raise NotAllowed("A school admin has everything already; their access is not changed here.")
    if set(u.base_role_codes) & {Role.PARENT, Role.STUDENT} and not set(u.base_role_codes) & set(STAFF_ROLES):
        raise ValidationFailed("Access is for staff. A parent or student has their own portal.")
    return u


@router.get("/people", summary="Staff with a sign-in: built-in roles, custom roles, and own access")
async def people(db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    from app.staff.models import StaffProfile

    staff_ids = set((await db.execute(select(StaffProfile.user_id).where(StaffProfile.signs_in))).scalars())
    staff_ids |= set((await db.execute(select(UserRole.user_id).where(UserRole.role.in_(STAFF_ROLES)))).scalars())
    rows = (await db.execute(select(User).where(User.id.in_(list(staff_ids) or [uuid.uuid4()]), User.is_active).order_by(User.full_name))).scalars().all()
    rn = {r.id: r.name for r in (await db.execute(select(OfficeRole))).scalars()}
    mem: dict = {}
    for m in (await db.execute(select(OfficeRoleMember))).scalars():
        mem.setdefault(m.user_id, []).append(rn.get(m.role_id, ""))
    own: dict = {}
    for p in (await db.execute(select(PersonAccess))).scalars():
        own[p.user_id] = own.get(p.user_id, 0) + 1
    return {"items": [{"id": str(u.id), "name": u.full_name, "code": u.username, "roles": [Role.LABELS[r] for r in u.base_role_codes if r in Role.LABELS],
                       "office_roles": sorted(mem.get(u.id, [])), "own": own.get(u.id, 0), "is_admin": Role.ADMIN in u.base_role_codes,
                       "is_me": u.id == user.id} for u in rows]}


@router.get("/people/{user_id}", summary="One person: every area they reach and where it comes from, their custom roles, their own access")
async def person(user_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    u = await db.get(User, user_id)
    if u is None:
        raise NotFound("That person is not there.")
    held = await areas_for(db, u.id)
    built: dict[str, list[str]] = {}
    for r in u.base_role_codes:
        for a in _builtin_areas(r):
            built.setdefault(a, []).append(Role.LABELS.get(r, r))
    own = {p.area: {"level": p.level, "until": p.until.isoformat() if p.until else None, "note": p.note}
           for p in (await db.execute(select(PersonAccess).where(PersonAccess.user_id == u.id))).scalars()}
    mine = [str(m.role_id) for m in (await db.execute(select(OfficeRoleMember).where(OfficeRoleMember.user_id == u.id))).scalars()]
    return {"id": str(u.id), "name": u.full_name, "code": u.username, "roles": [Role.LABELS.get(r, r) for r in u.base_role_codes],
            "is_admin": Role.ADMIN in u.base_role_codes, "office_roles": mine, "own": own,
            "areas": [{"key": k, "label": a["label"], "builtin": built.get(k, []), "level": held.get(k, {}).get("level"),
                       "from": held.get(k, {}).get("from", [])} for k, a in AREAS.items()]}


class PersonIn(BaseModel):
    office_roles: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    own: dict[str, dict] = Field(default_factory=dict)              # {area: {"level": view|change|none, "until": date|null, "note": ""}}


@router.put("/people/{user_id}", summary="Set one person's custom roles and own access (works at once)")
async def set_person(user_id: uuid.UUID, body: PersonIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    u = await _staff_person(db, user_id, user)
    before_roles = sorted(str(m.role_id) for m in (await db.execute(select(OfficeRoleMember).where(OfficeRoleMember.user_id == u.id))).scalars())
    before_own = {p.area: {"level": p.level, "until": p.until.isoformat() if p.until else None, "note": p.note}
                  for p in (await db.execute(select(PersonAccess).where(PersonAccess.user_id == u.id))).scalars()}
    own: dict = {}
    for area, v in body.own.items():
        lvl = (v or {}).get("level")
        if area not in AREAS or lvl not in ("view", "change", "none"):
            raise ValidationFailed("Choose View, Change or None for each area.")
        until = (v or {}).get("until") or None
        if until:
            try:
                d = date.fromisoformat(until)
            except ValueError as e:
                raise ValidationFailed("Write the date as dd/mm/yyyy.") from e
            if d < date.today():
                raise ValidationFailed("The 'until' date is already past.")
        own[area] = {"level": "view" if lvl == "change" and AREAS[area].get("view_only") else lvl, "until": until, "note": sv.clean((v or {}).get("note", ""))[:200]}
    names_before, names_after = await set_members_of(db, u.id, body.office_roles)
    await db.execute(delete(PersonAccess).where(PersonAccess.user_id == u.id))
    for area, v in own.items():
        db.add(PersonAccess(user_id=u.id, area=area, level=v["level"], until=date.fromisoformat(v["until"]) if v["until"] else None, note=v["note"]))
    after_roles = sorted(str(i) for i in set(body.office_roles))
    if (before_roles, before_own) != (after_roles, own):
        parts = []
        if names_before != names_after:
            parts.append("roles " + (", ".join(names_after) or "none"))
        if before_own != own:
            parts.append("own access " + (", ".join(f"{AREAS[k]['label']} {v['level']}" + (f" until {v['until']}" if v["until"] else "") for k, v in own.items()) or "none"))
        await _log(db, user, request, "person", str(u.id), {"office_roles": before_roles, "own": before_own}, {"office_roles": after_roles, "own": own},
                   f"{u.full_name}: " + "; ".join(parts))
    return {"ok": True}


# ------------------------------------------------------------------ who can…, history
@router.get("/who", summary="Who can open or change an area, and where it comes from")
async def who(area: str, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    if area not in AREAS:
        raise NotFound("No such area.")
    out = []
    staff = (await db.execute(select(User).join(UserRole, UserRole.user_id == User.id).where(User.is_active, UserRole.role.in_(STAFF_ROLES)))).scalars().unique().all()
    extra = set((await db.execute(select(OfficeRoleMember.user_id))).scalars()) | set((await db.execute(select(PersonAccess.user_id))).scalars())
    seen = {u.id for u in staff}
    others = (await db.execute(select(User).where(User.id.in_(list(extra - seen) or [uuid.uuid4()]), User.is_active))).scalars().all()
    for u in list(staff) + list(others):
        built = [Role.LABELS[r] for r in u.base_role_codes if r in STAFF_ROLES and area in _builtin_areas(r)]
        held = (await areas_for(db, u.id)).get(area)
        if Role.ADMIN in u.base_role_codes:
            out.append({"name": u.full_name, "code": u.username, "level": "change", "from": ["School admin"]})
        elif held or built:
            lvl = "change" if built or (held and held["level"] == "change") else "view"
            out.append({"name": u.full_name, "code": u.username, "level": lvl, "from": built + (held["from"] if held else [])})
    out.sort(key=lambda x: (x["level"] != "change", x["name"]))
    return {"area": AREAS[area]["label"], "items": out}


@router.get("/history", summary="Every access change, newest first")
async def history(db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    rows = (await db.execute(select(AccessChange, User).outerjoin(User, User.id == AccessChange.actor_id).order_by(AccessChange.at.desc()).limit(200))).all()
    return {"items": [{"id": str(c.id), "at": c.at.isoformat(), "by": u.full_name if u else "", "kind": c.kind, "summary": c.summary,
                       "undone": c.undone_at.isoformat() if c.undone_at else None, "can_undo": c.undone_at is None} for c, u in rows]}


@router.post("/history/{change_id}/undo", summary="Put an access change back as it was")
async def undo(change_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    c = await db.get(AccessChange, change_id)
    if c is None or c.undone_at is not None:
        raise NotFound("That change is not there, or was undone already.")
    b = c.before or {}
    if c.kind == "role":
        rid = uuid.UUID(c.target)
        r = await db.get(OfficeRole, rid)
        if not b:                                            # it was made: remove it
            if r is not None:
                await db.delete(r)
        else:
            if r is None:                                    # it was removed: make it again, with its people
                if (await db.execute(select(OfficeRole).where(OfficeRole.name.ilike(b["name"])))).first():
                    raise Conflict("A role with that name was made since; rename it first.")
                r = OfficeRole(id=rid, name=b["name"], description=b.get("description", ""), areas=b.get("areas", {}))
                db.add(r)
                await db.flush()
                for m in b.get("members", []):
                    if await db.get(User, uuid.UUID(m)):
                        db.add(OfficeRoleMember(role_id=rid, user_id=uuid.UUID(m)))
            else:
                r.name, r.description, r.areas = b["name"], b.get("description", ""), b.get("areas", {})
    elif c.kind == "person":
        uid = uuid.UUID(c.target)
        live = {r.id for r in (await db.execute(select(OfficeRole))).scalars()}
        await db.execute(delete(OfficeRoleMember).where(OfficeRoleMember.user_id == uid))
        for i in b.get("office_roles", []):
            if uuid.UUID(i) in live:
                db.add(OfficeRoleMember(role_id=uuid.UUID(i), user_id=uid))
        await db.execute(delete(PersonAccess).where(PersonAccess.user_id == uid))
        for area, v in (b.get("own") or {}).items():
            db.add(PersonAccess(user_id=uid, area=area, level=v["level"], until=date.fromisoformat(v["until"]) if v.get("until") else None, note=v.get("note", "")))
    c.undone_at = datetime.now(timezone.utc)
    await record(db, "access.undo", actor=user, entity_type="access", entity_id=c.target, request=request, summary=f"Undone: {c.summary}")
    return {"ok": True}
