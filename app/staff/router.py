"""Staff records and staff attendance (Phase 5a). See app/staff/models.py for the owner's decisions."""
from __future__ import annotations

import re
import secrets
import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.models import OfficeRoleMember
from app.students.completeness import staff_profile
from app.attendance.models import Mark
from app.attendance.router import current_session, holidays_between, off_reason
from app.audit.service import record
from app.auth.models import Role, User, UserRole
from app.core.db import get_db
from app.core.deps import ready_user, require
from app.core.errors import Conflict, NotAllowed, NotFound, ValidationFailed
from app.school.models import Section
from app.staff.models import LATES_PER_DAY, STAFF_ROLES, StaffDay, StaffProfile, StaffRegister
from app.students import service as sv
from app.auth.usernames import is_mobile, normalize
from app.core.security import hash_password
from app.students.router import today as school_today

router = APIRouter(prefix="/api/v1/staff", tags=["staff"])

OFFICE = (Role.ADMIN, Role.PRINCIPAL, Role.ACCOUNTS)       # see the staff list, mark staff attendance
CODE = re.compile(r"^EMP-(\d+)$")


async def _staff(db: AsyncSession, *, active_on: date | None = None, include_left: bool = True) -> list[tuple[User, StaffProfile | None]]:
    """Everyone who holds a staff role, with their record (a person added before records existed may have none)."""
    q = (select(User, StaffProfile).outerjoin(StaffProfile, StaffProfile.user_id == User.id)
         .where(or_(User.id.in_(select(UserRole.user_id).where(UserRole.role.in_(STAFF_ROLES))), StaffProfile.user_id.is_not(None))).order_by(User.full_name))
    rows: list[tuple[User, StaffProfile | None]] = [(u, p) for u, p in (await db.execute(q)).all()]
    if active_on is not None:
        rows = [(u, p) for u, p in rows if u.is_active and (p is None or ((p.joined_on is None or p.joined_on <= active_on) and (p.left_on is None or p.left_on >= active_on)))]
    elif not include_left:
        rows = [(u, p) for u, p in rows if u.is_active]
    return rows


def _row(u: User, p: StaffProfile | None) -> dict:
    return {"id": str(u.id), "code": u.username, "name": u.full_name, "roles": [r for r in u.role_codes if r in STAFF_ROLES],
            "parent_too": Role.PARENT in u.role_codes, "designation": p.designation if p else "", "mobile": p.mobile if p else "",
            "joined_on": p.joined_on.isoformat() if p and p.joined_on else None,
            "left_on": p.left_on.isoformat() if p and p.left_on else None, "active": u.is_active,
            "signed_in": u.last_login_at.isoformat() if u.last_login_at else None, "signs_in": p.signs_in if p else True,
            "profile": staff_profile(p)}


async def next_code(db: AsyncSession) -> str:
    nums = [int(m.group(1)) for n in (await db.execute(select(User.username).where(User.username.like("EMP-%")))).scalars() if (m := CODE.match(n))]
    return f"EMP-{(max(nums) + 1 if nums else 1):04d}"


# ------------------------------------------------------------------ the list and each person's record
@router.get("", summary="The staff (school admins, principal, accounts)")
async def staff_list(q: str = "", show: str = "active", db: AsyncSession = Depends(get_db), user: User = Depends(require(*OFFICE))) -> dict:
    rows = await _staff(db)
    counts = {"active": sum(1 for u, _ in rows if u.is_active), "left": sum(1 for u, _ in rows if not u.is_active)}
    rows = [(u, p) for u, p in rows if (u.is_active if show == "active" else not u.is_active if show == "left" else True)]
    t = sv.clean(q).lower()
    if t:
        rows = [(u, p) for u, p in rows if t in u.full_name.lower() or t in u.username.lower() or (p and (t in p.designation.lower() or t in p.mobile))]
    from app.access.models import OfficeRole

    rn = {r.id: r.name for r in (await db.execute(select(OfficeRole))).scalars()}
    mem: dict = {}
    for m in (await db.execute(select(OfficeRoleMember))).scalars():
        mem.setdefault(m.user_id, []).append(rn.get(m.role_id, ""))
    return {"items": [{**_row(u, p), "office_roles": sorted(mem.get(u.id, []))} for u, p in rows], "counts": counts, "can_add": Role.ADMIN in user.role_codes,
            "roles": {r: Role.LABELS[r] for r in STAFF_ROLES}}


@router.get("/options", summary="What the staff form needs")
async def options(db: AsyncSession = Depends(get_db), user: User = Depends(require(*OFFICE))) -> dict:
    from app.access.models import OfficeRole

    office = (await db.execute(select(OfficeRole).order_by(OfficeRole.name))).scalars().all()
    return {"next_code": await next_code(db),
            "roles": [{"code": r, "name": Role.LABELS[r]} for r in STAFF_ROLES], "can_change": Role.ADMIN in user.role_codes,
            "office_roles": [{"id": str(r.id), "name": r.name, "description": r.description} for r in office]}


async def _office_roles(db: AsyncSession, u: User, body: StaffIn, user: User, request: Request) -> None:
    """The custom roles ticked on the employee form (Access control keeps them, with history)."""
    if body.office_roles is None or Role.ADMIN in u.base_role_codes or u.id == user.id:
        return
    from app.access.models import AccessChange, OfficeRoleMember
    from app.access.router import set_members_of

    before = sorted(str(m.role_id) for m in (await db.execute(select(OfficeRoleMember).where(OfficeRoleMember.user_id == u.id))).scalars())
    names_before, names_after = await set_members_of(db, u.id, body.office_roles if body.signs_in else [])
    after = sorted(str(i) for i in set(body.office_roles if body.signs_in else []))
    if before != after:
        from app.access.models import PersonAccess

        own = {pa.area: {"level": pa.level, "until": pa.until.isoformat() if pa.until else None, "note": pa.note}
               for pa in (await db.execute(select(PersonAccess).where(PersonAccess.user_id == u.id))).scalars()}
        db.add(AccessChange(actor_id=user.id, kind="person", target=str(u.id), before={"office_roles": before, "own": own},
                            after={"office_roles": after, "own": own}, summary=f"{u.full_name}: roles " + (", ".join(names_after) or "none")))


class StaffIn(BaseModel):
    code: str = Field(default="", max_length=40)
    full_name: str = Field(min_length=2, max_length=120)
    designation: str = Field(default="", max_length=80)
    cnic: str = Field(default="", max_length=20)
    mobile: str = Field(default="", max_length=20)
    gender: str = Field(default="", max_length=1)
    address: str = Field(default="", max_length=300)
    qualification: str = Field(default="", max_length=120)
    joined_on: date | None = None
    roles: list[str] = Field(default_factory=list, max_length=5)
    leave_quota: int = Field(default=10, ge=0, le=60)
    signs_in: bool = True
    office_roles: list[uuid.UUID] | None = None          # custom roles (Access control); None = leave them as they are


def _apply(p: StaffProfile, body: StaffIn) -> None:
    p.designation, p.qualification, p.address = sv.clean(body.designation), sv.clean(body.qualification), sv.clean(body.address)
    p.cnic = sv.id_number(body.cnic, "CNIC", required=False)
    p.mobile = sv.mobile_number(body.mobile, required=False)
    if body.gender not in ("", "M", "F"):
        raise ValidationFailed("Choose male or female.")
    p.gender, p.joined_on, p.leave_quota = body.gender, body.joined_on, body.leave_quota


def _roles(body: StaffIn) -> list[UserRole]:
    roles = sorted(set(body.roles))
    if not body.signs_in:
        if roles or body.office_roles:
            raise ValidationFailed("Support staff without a sign-in have no roles.")
        return []
    if not roles and not body.office_roles:
        raise ValidationFailed("Choose at least one role (a built-in one, or a custom one from Access control).")
    if any(r not in STAFF_ROLES for r in roles):
        raise ValidationFailed("That is not a staff role.")
    return [UserRole(role=r) for r in roles]


@router.post("", summary="Add a member of staff, with their sign-in (school admins)")
async def add_staff(body: StaffIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require(Role.ADMIN))) -> dict:
    code = normalize(body.code) if body.code.strip() else await next_code(db)
    if is_mobile(code) or not re.fullmatch(r"[A-Z0-9][A-Z0-9\-]{1,39}", code):
        raise ValidationFailed("The employee code is letters, numbers and dashes, like EMP-0012.", details={"field": "code"})
    if (await db.execute(select(User.id).where(User.username == code))).first():
        raise Conflict(f"{code} is already someone's sign-in.", details={"field": "code"})
    roles = _roles(body)
    pw = sv.first_password() if body.signs_in else secrets.token_urlsafe(24)       # support staff: a password nobody knows
    u = User(username=code, full_name=sv.clean(body.full_name), password_hash=hash_password(pw), must_change_password=True, is_active=True, token_version=1)
    u.roles = roles
    db.add(u)
    await db.flush()
    p = StaffProfile(user_id=u.id, signs_in=body.signs_in)
    _apply(p, body)
    db.add(p)
    await db.flush()
    await _office_roles(db, u, body, user, request)
    await record(db, "staff.add", actor=user, entity_type="user", entity_id=str(u.id), request=request,
                 summary=f"Staff added: {u.full_name} ({code}), " + (", ".join(Role.LABELS[r.role] for r in roles) or "support staff, no sign-in"))
    return {"id": str(u.id), "code": code, "password": pw if body.signs_in else None}


async def _person(db: AsyncSession, uid: uuid.UUID, user: User) -> tuple[User, StaffProfile | None]:
    u = await db.get(User, uid)
    p = await db.get(StaffProfile, uid) if u is not None else None
    if u is None or (p is None and not set(u.role_codes) & set(STAFF_ROLES)):
        raise NotFound("No such member of staff.")
    return u, p


@router.get("/{uid}", summary="One member of staff")
async def staff_one(uid: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require(*OFFICE))) -> dict:
    u, p = await _person(db, uid, user)
    out = _row(u, p)
    secs = (await db.execute(select(Section).where(Section.class_teacher_id == u.id))).scalars().all()
    cur = await current_session(db)
    out.update({"cnic": p.cnic if p else "", "gender": p.gender if p else "", "address": p.address if p else "",
                "qualification": p.qualification if p else "", "leave_quota": p.leave_quota if p else 10,
                "left_reason": p.left_reason if p else "", "must_change_password": u.must_change_password,
                "class_teacher_of": len([s for s in secs if cur and s.session_id == cur.id]),
                "attendance": await person_summary(db, u, p), "is_me": u.id == user.id, "can_change": Role.ADMIN in user.role_codes,
                "office_roles": [str(m.role_id) for m in (await db.execute(select(OfficeRoleMember).where(OfficeRoleMember.user_id == u.id))).scalars()]})
    return out


async def _admins_left(db: AsyncSession, without: uuid.UUID) -> int:
    return (await db.execute(select(func.count()).select_from(UserRole).join(User, User.id == UserRole.user_id)
                             .where(UserRole.role == Role.ADMIN, User.is_active, User.id != without))).scalar_one()


@router.put("/{uid}", summary="Change a member of staff's record and roles (school admins)")
async def staff_change(uid: uuid.UUID, body: StaffIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require(Role.ADMIN))) -> dict:
    u, p = await _person(db, uid, user)
    new = _roles(body)
    if Role.ADMIN in u.role_codes and Role.ADMIN not in {r.role for r in new}:
        if u.id == user.id:
            raise ValidationFailed("You cannot take away your own school admin role. Another school admin can.")
        if not await _admins_left(db, u.id):
            raise ValidationFailed("The school must keep at least one school admin.")
    before = u.role_codes
    want = {r.role for r in new}                                         # a teacher who is also a parent stays a parent
    for r in list(u.roles):
        if r.role in STAFF_ROLES and r.role not in want:
            u.roles.remove(r)
        elif r.role in want:
            want.discard(r.role)
    await db.flush()
    for role in sorted(want):
        u.roles.append(UserRole(role=role))
    u.full_name = sv.clean(body.full_name)
    if p is None:
        p = StaffProfile(user_id=u.id, signs_in=True, leave_quota=10)
        db.add(p)
    _apply(p, body)
    pw = None
    was = p.signs_in
    p.signs_in = body.signs_in
    if body.signs_in and not was and u.is_active:
        pw = await sv.new_password(db, u)                                # now they sign in: a first password
    elif not body.signs_in and was:
        u.password_hash = hash_password(secrets.token_urlsafe(24))
        u.token_version += 1
    if before != sorted({r.role for r in u.roles}):
        u.token_version += 1                                             # new roles take effect at the next sign-in
    await _office_roles(db, u, body, user, request)
    await record(db, "staff.change", actor=user, entity_type="user", entity_id=str(u.id), request=request,
                 summary=f"Staff record changed: {u.full_name} ({u.username})", details={"roles_before": before, "roles": sorted({r.role for r in u.roles})})
    return {"ok": True, "code": u.username, "password": pw}


@router.post("/{uid}/password", summary="Give a member of staff a new first password (school admins)")
async def staff_password(uid: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require(Role.ADMIN))) -> dict:
    u, _ = await _person(db, uid, user)
    if u.id == user.id:
        raise ValidationFailed("Change your own password from Change password.")
    if not u.is_active:
        raise ValidationFailed("This person has left. Bring them back first.")
    p = await db.get(StaffProfile, u.id)
    if p is not None and not p.signs_in:
        raise ValidationFailed("This person does not sign in. Tick 'Signs in' on their record first.")
    pw = await sv.new_password(db, u)
    await record(db, "staff.password", actor=user, entity_type="user", entity_id=str(u.id), request=request,
                 summary=f"New first password for {u.full_name} ({u.username})")
    return {"code": u.username, "password": pw}


class LeftIn(BaseModel):
    left_on: date
    reason: str = Field(default="", max_length=200)


@router.post("/{uid}/left", summary="Record that a member of staff has left: their sign-in stops (school admins)")
async def staff_left(uid: uuid.UUID, body: LeftIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require(Role.ADMIN))) -> dict:
    u, p = await _person(db, uid, user)
    if u.id == user.id:
        raise ValidationFailed("You cannot mark yourself as left.")
    if Role.ADMIN in u.role_codes and not await _admins_left(db, u.id):
        raise ValidationFailed("The school must keep at least one school admin.")
    if p is None:
        p = StaffProfile(user_id=u.id)
        db.add(p)
    if p.joined_on and body.left_on < p.joined_on:
        raise ValidationFailed("The day they left is before the day they joined.")
    p.left_on, p.left_reason = body.left_on, sv.clean(body.reason)
    u.is_active = False
    u.token_version += 1                                                 # signed out everywhere
    n = 0
    for sec in (await db.execute(select(Section).where(Section.class_teacher_id == u.id))).scalars():
        sec.class_teacher_id = None
        n += 1
    await record(db, "staff.left", actor=user, entity_type="user", entity_id=str(u.id), request=request,
                 summary=f"Staff left: {u.full_name} ({u.username}) on {body.left_on:%d/%m/%Y}" + (f"; no longer class teacher of {n} section(s)" if n else ""))
    return {"ok": True, "sections_freed": n}


@router.post("/{uid}/back", summary="Bring back a member of staff who had left (school admins)")
async def staff_back(uid: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require(Role.ADMIN))) -> dict:
    u, p = await _person(db, uid, user)
    if p is not None:
        p.left_on, p.left_reason = None, ""
    if p is None or p.signs_in:
        pw: str | None = await sv.new_password(db, u)
    else:
        u.is_active, pw = True, None
    await record(db, "staff.back", actor=user, entity_type="user", entity_id=str(u.id), request=request, summary=f"Staff back: {u.full_name} ({u.username})")
    return {"code": u.username, "password": pw}


# ------------------------------------------------------------------ staff attendance
att = APIRouter(prefix="/api/v1/staff-attendance", tags=["staff attendance"])


def _check_day(on: date, hols: list) -> None:
    if on > school_today():
        raise ValidationFailed("That day has not come yet.")
    why = off_reason(on, hols)
    if why:
        raise ValidationFailed(f"The school is closed that day ({why}).")


@att.get("/day", summary="Staff attendance of a day")
async def staff_day(on: date | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(require(*OFFICE))) -> dict:
    on = on or school_today()
    hols = await holidays_between(db, on, on)
    people = await _staff(db, active_on=on)
    marks = {d.user_id: d for d in (await db.execute(select(StaffDay).where(StaffDay.on == on, StaffDay.user_id.in_([u.id for u, _ in people] or [uuid.UUID(int=0)])))).scalars()}
    reg = await db.get(StaffRegister, on)
    taker = await db.get(User, reg.taken_by) if reg and reg.taken_by else None
    return {"on": on.isoformat(), "today": school_today().isoformat(), "closed": off_reason(on, hols), "future": on > school_today(),
            "taken": reg is not None, "taken_by": taker.full_name if taker else "", "marks": Mark.LABELS,
            "people": [{"id": str(u.id), "code": u.username, "name": u.full_name, "designation": p.designation if p else "",
                        "mark": marks[u.id].mark if u.id in marks else Mark.PRESENT, "note": marks[u.id].note if u.id in marks else ""} for u, p in people]}


class StaffMarkIn(BaseModel):
    user_id: uuid.UUID
    mark: str = Field(pattern="^[PALV]$")
    note: str = Field(default="", max_length=120)


class StaffDayIn(BaseModel):
    on: date
    marks: list[StaffMarkIn] = Field(max_length=2000)


@att.put("/day", summary="Save the staff attendance of a day")
async def staff_day_save(body: StaffDayIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require(*OFFICE))) -> dict:
    _check_day(body.on, await holidays_between(db, body.on, body.on))
    allowed = {u.id for u, p in await _staff(db, active_on=body.on)}
    old = {d.user_id: d for d in (await db.execute(select(StaffDay).where(StaffDay.on == body.on))).scalars()}
    away = 0
    for m in body.marks:
        if m.user_id not in allowed:
            raise ValidationFailed("One of these people is not on your staff that day.")
        d = old.get(m.user_id)
        if d is None:
            d = StaffDay(user_id=m.user_id, on=body.on)
            db.add(d)
        d.mark, d.note, d.marked_by = m.mark, sv.clean(m.note), user.id
        away += m.mark != Mark.PRESENT
    reg = await db.get(StaffRegister, body.on)
    if reg is None:
        db.add(StaffRegister(on=body.on, taken_by=user.id))
    else:
        reg.taken_by = user.id
    await record(db, "staff.attendance", actor=user, entity_type="staff_day", entity_id=body.on.isoformat(), request=request,
                 summary=f"Staff attendance {body.on:%d/%m/%Y}: {len(body.marks)} people, {away} not present")
    return {"ok": True}


def _month(month: str) -> tuple[date, date]:
    m = re.fullmatch(r"(\d{4})-(\d{2})", month or "")
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise ValidationFailed("Choose a month.")
    start = date(int(m.group(1)), int(m.group(2)), 1)
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return start, end


async def counts(db: AsyncSession, uids: list[uuid.UUID], start: date, end: date) -> dict:
    """{user_id: {"A": n, "L": n, "V": n}} for marked days between start and end (only school days are ever marked)."""
    out: dict = {u: {"A": 0, "L": 0, "V": 0} for u in uids}
    rows = (await db.execute(select(StaffDay.user_id, StaffDay.mark, func.count()).where(StaffDay.user_id.in_(uids or [uuid.UUID(int=0)]),
                                                                                       StaffDay.on >= start, StaffDay.on <= end, StaffDay.mark != Mark.PRESENT)
                             .group_by(StaffDay.user_id, StaffDay.mark))).all()
    for uid, mark, n in rows:
        out[uid][mark] = n
    return out


async def leave_split(db: AsyncSession, uid: uuid.UUID, quota: int, start: date, end: date) -> dict:
    """Of the leave days between start and end, how many are paid (inside the session's quota) and how many unpaid.
    The quota is counted from the start of the session the month falls in."""
    cur = await current_session(db)
    s0 = cur.starts_on if cur and cur.starts_on <= start else date(start.year if start.month >= 4 else start.year - 1, 4, 1)
    before = (await db.execute(select(func.count()).select_from(StaffDay).where(StaffDay.user_id == uid, StaffDay.mark == Mark.LEAVE,
                                                                              StaffDay.on >= s0, StaffDay.on < start))).scalar_one()
    now = (await db.execute(select(func.count()).select_from(StaffDay).where(StaffDay.user_id == uid, StaffDay.mark == Mark.LEAVE,
                                                                           StaffDay.on >= start, StaffDay.on <= end))).scalar_one()
    left = max(quota - before, 0)
    return {"leave": now, "paid": min(now, left), "unpaid": max(now - left, 0), "quota_left_after": max(left - now, 0)}


async def person_summary(db: AsyncSession, u: User, p: StaffProfile | None) -> dict:
    cur = await current_session(db)
    start = cur.starts_on if cur else school_today().replace(month=1, day=1)
    end = school_today()
    c = (await counts(db, [u.id], start, end))[u.id]
    quota = p.leave_quota if p else 10
    return {"from": start.isoformat(), "absent": c["A"], "late": c["L"], "leave": c["V"], "quota": quota, "quota_left": max(quota - c["V"], 0),
            "lates_per_day": LATES_PER_DAY}


@att.get("/register", summary="A month of staff attendance, person by person")
async def staff_register(month: str, db: AsyncSession = Depends(get_db), user: User = Depends(require(*OFFICE))) -> dict:
    start, end = _month(month)
    hols = await holidays_between(db, start, end)
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    people = [(u, p) for u, p in await _staff(db) if
              (p is None or ((p.joined_on is None or p.joined_on <= end) and (p.left_on is None or p.left_on >= start)))]
    people = [(u, p) for u, p in people if u.is_active or (p and p.left_on)]
    marks: dict = {}
    for sd in (await db.execute(select(StaffDay).where(StaffDay.on >= start, StaffDay.on <= end))).scalars():
        marks[(sd.user_id, sd.on)] = sd.mark
    taken = set((await db.execute(select(StaffRegister.on).where(StaffRegister.on >= start, StaffRegister.on <= end))).scalars())
    c = await counts(db, [u.id for u, _ in people], start, end)
    out = []
    for u, p in people:
        row = []
        for d in days:
            if off_reason(d, hols):
                row.append("-")
            elif (p and p.joined_on and d < p.joined_on) or (p and p.left_on and d > p.left_on) or d > school_today():
                row.append("")
            else:
                row.append(marks.get((u.id, d), Mark.PRESENT if d in taken else "?"))
        out.append({"id": str(u.id), "code": u.username, "name": u.full_name, "designation": p.designation if p else "", "days": row,
                    "absent": c[u.id]["A"], "late": c[u.id]["L"], "leave": c[u.id]["V"]})
    return {"month": month, "days": [d.isoformat() for d in days], "off": {d.isoformat(): off_reason(d, hols) for d in days if off_reason(d, hols)},
            "people": out, "marks": Mark.LABELS}


@att.get("/mine", summary="My own attendance this session")
async def my_attendance(db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    if not set(user.role_codes) & set(STAFF_ROLES):
        raise NotAllowed("This is for staff.")
    return await person_summary(db, user, await db.get(StaffProfile, user.id))


async def home_numbers(db: AsyncSession, user: User) -> dict:
    """Today's staff attendance for the office home."""
    on = school_today()
    hols = await holidays_between(db, on, on)
    people = await _staff(db, active_on=on)
    if off_reason(on, hols):
        return {"closed": off_reason(on, hols), "staff": len(people)}
    reg = await db.get(StaffRegister, on)
    away = (await db.execute(select(StaffDay.mark, func.count()).where(StaffDay.on == on, StaffDay.user_id.in_([u.id for u, _ in people] or [uuid.UUID(int=0)]))
                             .group_by(StaffDay.mark))).all()
    a = {m: n for m, n in away}
    return {"closed": "", "staff": len(people), "taken": reg is not None, "absent": a.get("A", 0), "late": a.get("L", 0), "leave": a.get("V", 0)}


