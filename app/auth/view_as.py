"""View as (11.7), as in vist_lms: a school admin opens a teacher's, accountant's, principal's, parent's or student's
own screens, read-only, for 30 minutes, to see what they see (and help them on the phone).

- The admin's own sign-in is untouched; a second cookie (VIEW_COOKIE) names the person, signed and tied to this admin's
  session. app.core.deps turns the request into that person's, with `viewing_by` set to the admin.
- Nothing can be changed while viewing: main.py refuses every request but GET, HEAD and OPTIONS, except leaving the view
  and signing out. The person is not told and nothing is marked read.
- School admins cannot be viewed, and a view cannot be started inside another view.
- The start and the end are kept in the audit log, with who was viewed.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth.models import Role, User
from app.core.config import settings
from app.core.db import get_db
from app.core.deps import optional_user, session_user
from app.core.errors import NotAllowed, NotFound, NotSignedIn, ValidationFailed
from app.core.security import VIEW_COOKIE, VIEW_MINUTES, make_view_token, read_token

router = APIRouter(prefix="/api/v1/view-as", tags=["view as"])


async def _admin(request: Request, db: AsyncSession) -> User:
    real = await session_user(request, db)
    if real is None:
        raise NotSignedIn("Please sign in.")
    if Role.ADMIN not in real.base_role_codes:
        raise NotAllowed("Only a school admin can view as someone.")
    return real


@router.get("/people", summary="Find someone to view as: staff by name or code, parents by mobile or child, students by name or admission no.")
async def people(request: Request, q: str = "", db: AsyncSession = Depends(get_db)) -> dict:
    me = await _admin(request, db)
    t = q.strip().lower()
    if len(t) < 2:
        return {"items": []}
    like = f"%{t}%"
    from app.students.models import Family, Student

    found: dict[uuid.UUID, dict] = {}
    for u in (await db.execute(select(User).where(or_(func.lower(User.full_name).like(like), func.lower(User.username).like(like)))
                               .order_by(User.full_name).limit(30))).scalars():
        found[u.id] = {"user": u, "detail": u.username}
    # a parent by a child's name or admission no.; a student's own sign-in by their admission no.
    kids = (await db.execute(select(Student, Family).join(Family, Family.id == Student.family_id)
                             .where(or_(func.lower(Student.full_name).like(like), func.lower(Student.admission_no).like(like))).limit(20))).all()
    for s, f in kids:
        for uid, what in ((f.parent_user_id, f"Parent of {s.full_name} ({s.admission_no})"), (s.user_id, f"Student {s.admission_no}")):
            if uid and uid not in found:
                who = await db.get(User, uid)
                if who:
                    found[uid] = {"user": who, "detail": what}
    from app.access.models import OfficeRoleMember

    with_office = set((await db.execute(select(OfficeRoleMember.user_id).where(OfficeRoleMember.user_id.in_(list(found) or [uuid.uuid4()])))).scalars())
    out = []
    for x in list(found.values())[:40]:
        u = x["user"]
        roles = u.base_role_codes
        why = "" if u.is_active else "Their account is switched off."
        if Role.ADMIN in roles:
            why = "School admins cannot be viewed."
        elif not roles and u.id not in with_office:
            why = "No role, so no screens."
        elif u.id == me.id:
            why = "This is you."
        out.append({"id": str(u.id), "name": u.full_name, "detail": x["detail"], "roles": [Role.LABELS.get(r, r) for r in roles],
                    "can_view": not why, "why_not": why})
    return {"items": out}


class StartIn(BaseModel):
    user_id: uuid.UUID


@router.post("/start", summary="Open this person's screens, read-only, for 30 minutes (school admins)")
async def start(body: StartIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)) -> dict:
    me = await _admin(request, db)
    view = read_token(request.cookies.get(VIEW_COOKIE, ""))
    if view and view.get("kind") == "view":
        raise ValidationFailed("You are viewing someone already. Exit that view first.")
    u = await db.get(User, body.user_id)
    if u is None:
        raise NotFound("That person is not there.")
    if Role.ADMIN in u.base_role_codes:
        raise NotAllowed("School admins cannot be viewed.")
    from app.access.models import OfficeRoleMember

    office_role = (await db.execute(select(OfficeRoleMember).where(OfficeRoleMember.user_id == u.id).limit(1))).first()
    if not u.is_active or not (u.base_role_codes or office_role):
        raise ValidationFailed("This account is switched off or has no role, so there is nothing to view.")
    response.set_cookie(VIEW_COOKIE, make_view_token(me.id, me.token_version, u.id), max_age=VIEW_MINUTES * 60, httponly=True,
                        secure=settings.cookie_secure, samesite="strict", path="/")
    await record(db, "view_as.start", actor=me, entity_type="user", entity_id=str(u.id), request=request,
                 summary=f"Viewing as {u.full_name} ({u.username}), read-only for {VIEW_MINUTES} minutes")
    return {"redirect": "/home", "minutes": VIEW_MINUTES, "name": u.full_name}


@router.post("/stop", summary="Leave the view: back to your own screens")
async def stop(request: Request, response: Response, db: AsyncSession = Depends(get_db)) -> dict:
    view = read_token(request.cookies.get(VIEW_COOKIE, ""))
    response.delete_cookie(VIEW_COOKIE, path="/")
    me = await session_user(request, db)
    if me is not None and view and view.get("kind") == "view" and view.get("va") == str(me.id):
        seen = await db.get(User, uuid.UUID(view["sub"]))
        await record(db, "view_as.stop", actor=me, entity_type="user", entity_id=view["sub"], request=request,
                     summary=f"Stopped viewing as {seen.full_name if seen else 'someone'}")
    return {"redirect": "/admin/view-as"}


@router.get("/now", summary="Whether this browser is viewing someone, and who")
async def now(request: Request, db: AsyncSession = Depends(get_db)) -> dict:
    u = await optional_user(request, db)
    by = getattr(u, "viewing_by", None) if u else None
    return {"viewing": bool(by), "name": u.full_name if by and u else None}


# the paths that still work while viewing (everything else that changes something is refused)
READ_ONLY_ALLOWED = ("/api/v1/view-as/stop", "/api/v1/auth/logout")
