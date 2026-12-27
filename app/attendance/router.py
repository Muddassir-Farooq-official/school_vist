"""Attendance (Phase 3): class teachers, the school calendar, the daily roll call, corrections, monthly registers, and each
student's attendance for the office, the parent and the student."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.attendance.models import Attendance, Correction, Fix, Holiday, Mark, MonthLock, RollCall
from app.audit.service import record
from app.auth.models import Role, User, UserRole
from app.core.db import get_db
from app.core.deps import ready_user, require
from app.core.errors import NotAllowed, NotFound, ValidationFailed
from app.school.models import ClassGroup, SchoolClass, Section, Session
from app.students import service as sv
from app.students.models import Family, Status, Student
from app.students.router import today as school_today

router = APIRouter(prefix="/api/v1/attendance", tags=["attendance"])
admin = require(Role.ADMIN)
OFFICE = (Role.ADMIN, Role.PRINCIPAL)          # take or correct any roll call
TEACHER_DAYS_BACK = 2                                             # a class teacher can still change the last two school days


# ------------------------------------------------------------------ the calendar
async def holidays_between(db: AsyncSession, start: date, end: date) -> list[Holiday]:
    return list((await db.execute(select(Holiday).where(Holiday.starts_on <= end, Holiday.ends_on >= start).order_by(Holiday.starts_on))).scalars())


def off_reason(d: date, hols: list[Holiday]) -> str:
    if d.weekday() == 6:
        return "Sunday"
    for h in hols:
        if h.starts_on <= d <= h.ends_on:
            return h.name
    return ""


async def school_days(db: AsyncSession, start: date, end: date) -> list[date]:
    hols = await holidays_between(db, start, end)
    out, d = [], start
    while d <= end:
        if not off_reason(d, hols):
            out.append(d)
        d += timedelta(days=1)
    return out


async def current_session(db: AsyncSession) -> Session | None:
    return (await db.execute(select(Session).where(Session.is_current))).scalar_one_or_none()


def _label(cls: SchoolClass, g: ClassGroup | None, sec: Section) -> str:
    return f"{cls.name}{' ' + g.name if g else ''} - {sec.letter}"


async def _section_rows(db: AsyncSession, where) -> list[tuple[Section, SchoolClass, ClassGroup | None]]:
    q = (select(Section, SchoolClass, ClassGroup).join(SchoolClass, SchoolClass.id == Section.class_id)
         .outerjoin(ClassGroup, ClassGroup.id == Section.group_id)
         .where(*where).order_by(SchoolClass.position, ClassGroup.position, Section.letter))
    return list((await db.execute(q)).all())


def _office(user: User) -> bool:
    return bool(set(OFFICE) & set(user.role_codes))


def can_take(user: User, sec: Section) -> bool:
    if _office(user):
        return True
    return sec.class_teacher_id == user.id


# ------------------------------------------------------------------ setup: class teachers and holidays
@router.get("/setup", summary="Class teachers of this session's sections, the teachers to choose from, and the holidays")
async def setup(db: AsyncSession = Depends(get_db), user: User = Depends(require(*OFFICE))) -> dict:
    cur = await current_session(db)
    rows = await _section_rows(db, [Section.session_id == cur.id]) if cur else []
    teachers = (await db.execute(select(User).join(UserRole, UserRole.user_id == User.id).where(UserRole.role == Role.TEACHER, User.is_active)
                                 .order_by(User.full_name))).scalars().unique().all()
    hols = (await db.execute(select(Holiday).where(Holiday.ends_on >= (cur.starts_on if cur else date.min)).order_by(Holiday.starts_on))).scalars().all()
    return {"session": cur.name if cur else None,
            "sections": [{"id": str(sec.id), "label": _label(c, g, sec), "class_teacher_id": str(sec.class_teacher_id) if sec.class_teacher_id else None}
                         for sec, c, g in rows],
            "teachers": [{"id": str(t.id), "name": t.full_name, "username": t.username} for t in teachers],
            "holidays": [{"id": str(h.id), "name": h.name, "starts_on": h.starts_on.isoformat(), "ends_on": h.ends_on.isoformat()} for h in hols],
            "can_change": Role.ADMIN in user.role_codes}


class TeacherIn(BaseModel):
    section_id: uuid.UUID
    user_id: uuid.UUID | None = None


@router.put("/class-teacher", summary="Choose (or clear) a section's class teacher")
async def set_class_teacher(body: TeacherIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    sec = await db.get(Section, body.section_id)
    if sec is None:
        raise NotFound("That section is not there.")
    name = "nobody"
    if body.user_id:
        t = await db.get(User, body.user_id)
        if t is None or Role.TEACHER not in t.role_codes:
            raise ValidationFailed("Choose a teacher.")
        name = t.full_name
    sec.class_teacher_id = body.user_id
    cls = await db.get(SchoolClass, sec.class_id)
    await record(db, "attendance.class_teacher", actor=user, entity_type="section", entity_id=str(sec.id), request=request,
                 summary=f"Class teacher of {cls.name if cls else ''} {sec.letter}: {name}")
    return {"ok": True}


class HolidayIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    starts_on: date
    ends_on: date | None = None


@router.post("/holidays", status_code=201, summary="Add a holiday (one day or a vacation)")
async def add_holiday(body: HolidayIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    end = body.ends_on or body.starts_on
    if end < body.starts_on:
        raise ValidationFailed("The last day is before the first day.")
    if (end - body.starts_on).days > 120:
        raise ValidationFailed("A holiday can be at most 120 days long.")
    h = Holiday(name=sv.clean(body.name), starts_on=body.starts_on, ends_on=end)
    db.add(h)
    await db.flush()
    await record(db, "attendance.holiday", actor=user, entity_type="holiday", entity_id=str(h.id), request=request,
                 summary=f"Holiday added: {h.name} ({h.starts_on.strftime('%d/%m/%Y')}" + (f" to {end.strftime('%d/%m/%Y')})" if end != h.starts_on else ")"))
    return {"id": str(h.id)}


@router.delete("/holidays/{holiday_id}", summary="Remove a holiday")
async def remove_holiday(holiday_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    h = await db.get(Holiday, holiday_id)
    if h is None:
        raise NotFound("That holiday is not there.")
    await record(db, "attendance.holiday", actor=user, entity_type="holiday", entity_id=str(h.id), request=request, summary=f"Holiday removed: {h.name}")
    await db.delete(h)
    return {"ok": True}


# ------------------------------------------------------------------ the roll call
async def _day_check(db: AsyncSession, on: date) -> str:
    """Why there is no roll call on that day ('' when there is one)."""
    cur = await current_session(db)
    if cur is None:
        return "There is no current session."
    if on > school_today():
        return "That day has not come yet."
    if not (cur.starts_on <= on <= cur.ends_on):
        return "That day is not in the current session."
    return off_reason(on, await holidays_between(db, on, on))


@router.get("/day", summary="The sections whose roll call this person takes on a day, and whether each is taken")
async def day(on: date | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    on = on or school_today()
    cur = await current_session(db)
    if not (_office(user) or Role.TEACHER in user.role_codes):
        raise NotAllowed("Roll call is for teachers and the office.")
    where = [Section.session_id == (cur.id if cur else uuid.UUID(int=0))]
    if not _office(user):
        where.append(Section.class_teacher_id == user.id)
    rows = await _section_rows(db, where)
    ids = [sec.id for sec, *_ in rows]
    taken = {r.section_id: r for r in (await db.execute(select(RollCall).where(RollCall.on == on, RollCall.section_id.in_(ids or [uuid.UUID(int=0)])))).scalars()}
    counts = dict((await db.execute(select(Student.section_id, func.count()).where(Student.status == Status.ACTIVE, Student.section_id.in_(ids or [uuid.UUID(int=0)]))
                                    .group_by(Student.section_id))).all())
    marks: dict[uuid.UUID, dict[str, int]] = {}
    for sid, mark, n in (await db.execute(select(Attendance.section_id, Attendance.mark, func.count()).where(Attendance.on == on, Attendance.section_id.in_(ids or [uuid.UUID(int=0)]))
                                         .group_by(Attendance.section_id, Attendance.mark))).all():
        marks.setdefault(sid, {})[mark] = n
    teachers = {u.id: u.full_name for u in (await db.execute(select(User).where(User.id.in_([s.class_teacher_id for s, *_ in rows if s.class_teacher_id] or [uuid.UUID(int=0)])))).scalars()}
    why = await _day_check(db, on)
    return {"on": on.isoformat(), "today": school_today().isoformat(), "closed": why, "labels": Mark.LABELS,
            "sections": [{"id": str(sec.id), "label": _label(c, g, sec), "students": counts.get(sec.id, 0),
                          "taken": sec.id in taken, "marks": marks.get(sec.id, {}), "class_teacher": teachers.get(sec.class_teacher_id) if sec.class_teacher_id else None}
                         for sec, c, g in rows]}


async def _section_for(db: AsyncSession, user: User, section_id: uuid.UUID) -> Section:
    sec = await db.get(Section, section_id)
    if sec is None or not can_take(user, sec):
        raise NotFound("That section is not there, or its roll call is not yours to take.")
    return sec


def _editable(user: User, on: date, days: list[date]) -> bool:
    if _office(user):
        return True
    return on in days[-(TEACHER_DAYS_BACK + 1):]


@router.get("/sections/{section_id}", summary="A section's students for the roll call on a day (present until marked otherwise)")
async def section_day(section_id: uuid.UUID, on: date | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    sec = await _section_for(db, user, section_id)
    on = on or school_today()
    why = await _day_check(db, on)
    kids = (await db.execute(select(Student).where(Student.section_id == sec.id, Student.status == Status.ACTIVE).order_by(Student.roll_no, Student.full_name))).scalars().all()
    have = {a.student_id: a for a in (await db.execute(select(Attendance).where(Attendance.on == on, Attendance.section_id == sec.id))).scalars()}
    rc = await db.get(RollCall, (sec.id, on))
    cls = await db.get(SchoolClass, sec.class_id)
    g = await db.get(ClassGroup, sec.group_id) if sec.group_id else None
    recent = await school_days(db, on - timedelta(days=14), school_today())
    taker = await db.get(User, rc.taken_by) if rc and rc.taken_by else None
    locked = await is_locked(db, on)
    can_edit = not why and not locked and _editable(user, on, recent)
    waiting = (await db.execute(select(Correction.id).where(Correction.section_id == sec.id, Correction.on == on, Correction.state == Fix.PENDING))).first()
    return {"section": {"id": str(sec.id), "label": _label(cls, g, sec) if cls else ""}, "on": on.isoformat(), "closed": why, "taken": rc is not None,
            "taken_by": taker.full_name if taker else None, "can_edit": can_edit, "labels": Mark.LABELS, "locked": locked,
            "can_ask": not why and not can_edit and rc is not None and not waiting, "correction_waiting": bool(waiting),
            "students": [{"id": str(s.id), "name": s.full_name, "admission_no": s.admission_no, "roll_no": s.roll_no, "has_photo": bool(s.photo),
                          "mark": have[s.id].mark if s.id in have else Mark.PRESENT, "note": have[s.id].note if s.id in have else ""} for s in kids]}


class MarksIn(BaseModel):
    on: date
    marks: dict[uuid.UUID, str] = Field(max_length=500)
    notes: dict[uuid.UUID, str] = Field(default_factory=dict)


@router.put("/sections/{section_id}", summary="Save a section's roll call for a day (every student; the ones not sent are present)")
async def save_section(section_id: uuid.UUID, body: MarksIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    sec = await _section_for(db, user, section_id)
    why = await _day_check(db, body.on)
    if why:
        raise ValidationFailed(f"No roll call on that day: {why}.")
    if await is_locked(db, body.on):
        raise ValidationFailed("That month's attendance is locked. Ask for a correction instead.")
    recent = await school_days(db, body.on - timedelta(days=14), school_today())
    if not _editable(user, body.on, recent):
        raise NotAllowed("That day is too far back for a teacher to change: ask for a correction.")
    kids = {s.id: s for s in (await db.execute(select(Student).where(Student.section_id == sec.id, Student.status == Status.ACTIVE))).scalars()}
    bad = [m for m in body.marks.values() if m not in Mark.ALL]
    if bad:
        raise ValidationFailed("A mark must be present, absent, late or leave.")
    have = {a.student_id: a for a in (await db.execute(select(Attendance).where(Attendance.on == body.on, Attendance.section_id == sec.id))).scalars()}
    newly_absent: list[Student] = []
    for sid, s in kids.items():
        mark = body.marks.get(sid, Mark.PRESENT)
        note = sv.clean(body.notes.get(sid, ""))[:120]
        a = have.get(sid)
        if a is None:
            db.add(Attendance(student_id=sid, on=body.on, section_id=sec.id, mark=mark, note=note, marked_by=user.id))
            if mark == Mark.ABSENT:
                newly_absent.append(s)
        elif a.mark != mark or a.note != note:
            if mark == Mark.ABSENT and a.mark != Mark.ABSENT:
                newly_absent.append(s)
            a.mark, a.note, a.marked_by = mark, note, user.id
    first = await db.get(RollCall, (sec.id, body.on)) is None
    if first:
        db.add(RollCall(section_id=sec.id, on=body.on, taken_by=user.id))
    await db.flush()
    counts = {m: 0 for m in Mark.ALL}
    for sid in kids:
        counts[body.marks.get(sid, Mark.PRESENT)] += 1
    cls = await db.get(SchoolClass, sec.class_id)
    await record(db, "attendance.roll_call", actor=user, entity_type="section", entity_id=str(sec.id), request=request,
                 summary=f"Roll call {cls.name if cls else ''} {sec.letter} on {body.on.strftime('%d/%m/%Y')}" + ("" if first else " (changed)") + ": "
                 + ", ".join(f"{Mark.LABELS[m].lower()} {n}" for m, n in counts.items() if n))
    if newly_absent and body.on == school_today():
        from app.messages.service import absence_notices     # the parents are told, in the portal and by push
        await absence_notices(db, newly_absent, body.on)
    return {"ok": True, "counts": counts, "students": len(kids)}


async def is_locked(db: AsyncSession, on: date) -> bool:
    return await db.get(MonthLock, f"{on.year}-{on.month:02d}") is not None


# ------------------------------------------------------------------ registers and summaries
def month_bounds(m: str) -> tuple[date, date]:
    try:
        y, mo = (int(x) for x in m.split("-")[:2])
        start = date(y, mo, 1)
    except (ValueError, TypeError):
        raise ValidationFailed("Choose the month, like 2026-12.") from None
    end = date(y + (mo == 12), mo % 12 + 1, 1) - timedelta(days=1)
    return start, end


@router.get("/register", summary="A section's monthly register: every student, every school day, with totals")
async def register(section_id: uuid.UUID, month: str, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    sec = await _section_for(db, user, section_id)
    start, end = month_bounds(month)
    end = min(end, school_today())
    cur = await current_session(db)
    if cur:
        start, end = max(start, cur.starts_on), min(end, cur.ends_on)
    days = await school_days(db, start, end) if start <= end else []
    kids = (await db.execute(select(Student).where(or_(Student.section_id == sec.id,
                                                         Student.id.in_(select(Attendance.student_id).where(Attendance.section_id == sec.id, Attendance.on >= start, Attendance.on <= end))))
                             .order_by(Student.roll_no, Student.full_name))).scalars().all()
    marks: dict[uuid.UUID, dict[date, str]] = {}
    for a in (await db.execute(select(Attendance).where(Attendance.section_id == sec.id, Attendance.on >= start, Attendance.on <= end))).scalars():
        marks.setdefault(a.student_id, {})[a.on] = a.mark
    taken = set((await db.execute(select(RollCall.on).where(RollCall.section_id == sec.id, RollCall.on >= start, RollCall.on <= end))).scalars())
    cls = await db.get(SchoolClass, sec.class_id)
    g = await db.get(ClassGroup, sec.group_id) if sec.group_id else None
    rows = []
    for s in kids:
        m = marks.get(s.id, {})
        cells = [m.get(d, "") for d in days]
        present = sum(1 for c in cells if c in Mark.AT_SCHOOL)
        counted = sum(1 for c in cells if c)
        rows.append({"id": str(s.id), "name": s.full_name, "admission_no": s.admission_no, "roll_no": s.roll_no, "cells": cells,
                     "present": present, "absent": cells.count(Mark.ABSENT), "late": cells.count(Mark.LATE), "leave": cells.count(Mark.LEAVE),
                     "percent": round(100 * present / counted) if counted else None})
    return {"section": _label(cls, g, sec) if cls else "", "month": start.strftime("%Y-%m"), "days": [d.isoformat() for d in days],
            "taken": [d.isoformat() for d in days if d in taken], "rows": rows, "labels": Mark.LABELS}


async def student_summary(db: AsyncSession, s: Student, month: date | None = None) -> dict:
    """Days at school out of days marked, this month and this session, and the last absences."""
    today = school_today()
    cur = await current_session(db)
    first = (month or today).replace(day=1)

    async def count(start: date, end: date) -> dict:
        rows = dict((await db.execute(select(Attendance.mark, func.count()).where(Attendance.student_id == s.id, Attendance.on >= start, Attendance.on <= end)
                                      .group_by(Attendance.mark))).all())
        marked = sum(rows.values())
        here = rows.get(Mark.PRESENT, 0) + rows.get(Mark.LATE, 0)
        return {"marked": marked, "present": rows.get(Mark.PRESENT, 0), "late": rows.get(Mark.LATE, 0), "absent": rows.get(Mark.ABSENT, 0),
                "leave": rows.get(Mark.LEAVE, 0), "percent": round(100 * here / marked) if marked else None}
    month_end = min(date(first.year + (first.month == 12), first.month % 12 + 1, 1) - timedelta(days=1), today)
    now = (await db.execute(select(Attendance).where(Attendance.student_id == s.id, Attendance.on == today))).scalar_one_or_none()
    last = (await db.execute(select(Attendance).where(Attendance.student_id == s.id, Attendance.mark.in_((Mark.ABSENT, Mark.LEAVE)))
                             .order_by(Attendance.on.desc()).limit(8))).scalars().all()
    return {"month_name": first.strftime("%B %Y"), "month": await count(first, month_end),
            "session": await count(cur.starts_on, today) if cur else None, "today": now.mark if now else None, "today_label": Mark.LABELS[now.mark] if now else None,
            "away": [{"on": a.on.isoformat(), "mark": a.mark, "label": Mark.LABELS[a.mark], "note": a.note} for a in last]}


@router.get("/students/{student_id}", summary="One student's attendance (office staff, their class teacher, their parent or the student)")
async def student(student_id: uuid.UUID, month: str = "", db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    s = await db.get(Student, student_id)
    if s is None:
        raise NotFound("That student is not there.")
    roles = set(user.role_codes)
    ok = bool(roles & set(sv.STAFF))
    if not ok and s.section_id:
        sec = await db.get(Section, s.section_id)
        ok = bool(sec and sec.class_teacher_id == user.id)
    if not ok:
        fam = await db.get(Family, s.family_id)
        ok = (fam is not None and fam.parent_user_id == user.id) or s.user_id == user.id
    if not ok:
        raise NotFound("That student is not there.")
    return await student_summary(db, s, month_bounds(month)[0] if month else None)


async def home_numbers(db: AsyncSession, user: User) -> dict:
    """Today, for the office's home: sections taken / to take, and who is at school."""
    d = await day(None, db, user)
    secs = d["sections"]
    taken = [x for x in secs if x["taken"]]
    here = sum(x["marks"].get(Mark.PRESENT, 0) + x["marks"].get(Mark.LATE, 0) for x in taken)
    marked = sum(sum(x["marks"].values()) for x in taken)
    return {"closed": d["closed"], "sections": len(secs), "taken": len(taken), "not_taken": [x["label"] for x in secs if not x["taken"] and x["students"]][:8],
            "not_taken_count": sum(1 for x in secs if not x["taken"] and x["students"]), "absent": sum(x["marks"].get(Mark.ABSENT, 0) for x in taken),
            "percent": round(100 * here / marked) if marked else None}


async def teacher_today(db: AsyncSession, user: User) -> list[dict]:
    d = await day(None, db, user)
    return [{"id": x["id"], "label": x["label"], "taken": x["taken"], "students": x["students"], "closed": d["closed"]} for x in d["sections"]]



# ------------------------------------------------------------------ the Attendance hub (as in vist_lms)
ATTENTION_CAP = 200


@router.get("/attention", summary="Needs attention: past school days whose roll call nobody took (oldest first)")
async def attention(db: AsyncSession = Depends(get_db), user: User = Depends(require(*OFFICE))) -> dict:
    cur = await current_session(db)
    if cur is None:
        return {"items": [], "total": 0, "cap": ATTENTION_CAP}
    end = min(school_today() - timedelta(days=1), cur.ends_on)
    # from the first roll call the school ever took this session: days before it started using attendance are not asked
    first = (await db.execute(select(func.min(RollCall.on)).where(RollCall.on >= cur.starts_on, RollCall.on <= cur.ends_on))).scalar_one()
    if first is None:
        return {"items": [], "total": 0, "cap": ATTENTION_CAP, "since": None}
    days = await school_days(db, first, end) if end >= first else []
    rows = await _section_rows(db, [Section.session_id == cur.id])
    taken = {(r.section_id, r.on) for r in (await db.execute(select(RollCall).where(RollCall.on >= cur.starts_on, RollCall.on <= end))).scalars()}
    has_kids = {sid for (sid,) in (await db.execute(select(Student.section_id).where(Student.status == Status.ACTIVE).distinct())).all()}
    teachers = {u.id: u.full_name for u in (await db.execute(select(User).where(User.id.in_([s.class_teacher_id for s, *_ in rows if s.class_teacher_id] or [uuid.UUID(int=0)])))).scalars()}
    locks = {m for (m,) in (await db.execute(select(MonthLock.month))).all()}
    out = []
    for d in days:
        for sec, c, g in rows:
            if sec.id in has_kids and (sec.id, d) not in taken:
                out.append({"on": d.isoformat(), "section_id": str(sec.id), "section": _label(c, g, sec),
                            "class_teacher": teachers.get(sec.class_teacher_id, "") if sec.class_teacher_id else "",
                            "locked": f"{d.year}-{d.month:02d}" in locks})
    return {"items": out[:ATTENTION_CAP], "total": len(out), "cap": ATTENTION_CAP, "since": first.isoformat()}


@router.get("/teachers", summary="Class teachers: who took the roll call on a day, and how punctual they were between two days")
async def teachers(on: date | None = None, start: date | None = None, end: date | None = None, db: AsyncSession = Depends(get_db),
                   user: User = Depends(require(*OFFICE))) -> dict:
    cur = await current_session(db)
    on = on or school_today()
    end = min(end or school_today(), school_today())
    start = start or (end - timedelta(days=30))
    if start > end:
        raise ValidationFailed("The first day is after the last.")
    if (end - start).days > 400:
        raise ValidationFailed("Choose at most a year.")
    rows = await _section_rows(db, [Section.session_id == (cur.id if cur else uuid.UUID(int=0))])
    people = {u.id: u.full_name for u in (await db.execute(select(User).where(User.id.in_([s.class_teacher_id for s, *_ in rows if s.class_teacher_id] or [uuid.UUID(int=0)])))).scalars()}
    calls = {(r.section_id, r.on): r for r in (await db.execute(select(RollCall).where(RollCall.on >= min(start, on), RollCall.on <= max(end, on)))).scalars()}
    takers = {u.id: u.full_name for u in (await db.execute(select(User).where(User.id.in_({r.taken_by for r in calls.values() if r.taken_by} or {uuid.UUID(int=0)})))).scalars()}
    why = await _day_check(db, on)

    def local_day(t: datetime) -> date:
        from zoneinfo import ZoneInfo

        from app.core.config import settings
        return t.astimezone(ZoneInfo(settings.institute_timezone)).date()

    day_rows = []
    for sec, c, g in rows:
        r = calls.get((sec.id, on))
        day_rows.append({"section_id": str(sec.id), "section": _label(c, g, sec), "class_teacher": people.get(sec.class_teacher_id, "") if sec.class_teacher_id else "",
                         "taken": r is not None, "taken_by": takers.get(r.taken_by, "") if r and r.taken_by else "",
                         "at": r.taken_at.isoformat() if r else None, "on_time": bool(r and local_day(r.taken_at) == on)})
    days = await school_days(db, start, end)
    stats: dict = {}
    for sec, *_ in rows:
        if not sec.class_teacher_id:
            continue
        st = stats.setdefault(sec.class_teacher_id, {"name": people.get(sec.class_teacher_id, ""), "due": 0, "on_time": 0, "late": 0, "never": 0})
        for d in days:
            r = calls.get((sec.id, d))
            st["due"] += 1
            if r is None:
                st["never"] += 1
            elif local_day(r.taken_at) == d:
                st["on_time"] += 1
            else:
                st["late"] += 1
    punct = sorted(({**v, "percent": round(100 * v["on_time"] / v["due"]) if v["due"] else None} for v in stats.values()), key=lambda x: (x["percent"] or 0, x["name"]))
    return {"on": on.isoformat(), "closed": why, "sections": day_rows, "start": start.isoformat(), "end": end.isoformat(), "punctuality": punct}


# ---- correction requests
class FixIn(BaseModel):
    section_id: uuid.UUID
    on: date
    marks: dict[uuid.UUID, str] = Field(max_length=500)
    reason: str = Field(min_length=3, max_length=300)


@router.post("/corrections", status_code=201, summary="Ask for a correction to a roll call the class teacher can no longer change")
async def ask_correction(body: FixIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    sec = await _section_for(db, user, body.section_id)
    if await db.get(RollCall, (sec.id, body.on)) is None:
        raise ValidationFailed("That day's roll call was never taken: the office takes it from Needs attention.")
    if (await db.execute(select(Correction.id).where(Correction.section_id == sec.id, Correction.on == body.on, Correction.state == Fix.PENDING))).first():
        raise ValidationFailed("A correction for that day is already waiting.")
    have = {a.student_id: a.mark for a in (await db.execute(select(Attendance).where(Attendance.on == body.on, Attendance.section_id == sec.id))).scalars()}
    kids = {s.id: s for s in (await db.execute(select(Student).where(Student.section_id == sec.id))).scalars()}
    changes = []
    for sid, mark in body.marks.items():
        if mark not in Mark.ALL:
            raise ValidationFailed("A mark must be present, absent, late or leave.")
        if sid not in kids:
            raise ValidationFailed("One of those students is not in this section.")
        was = have.get(sid, Mark.PRESENT)
        if was != mark:
            changes.append({"student_id": str(sid), "name": kids[sid].full_name, "was": was, "mark": mark})
    if not changes:
        raise ValidationFailed("Nothing would change: mark the students as they should be.")
    c = Correction(section_id=sec.id, on=body.on, changes=changes, reason=sv.clean(body.reason), asked_by=user.id)
    db.add(c)
    await db.flush()
    await record(db, "attendance.correction", actor=user, entity_type="section", entity_id=str(sec.id), request=request,
                 summary=f"Correction asked for {body.on:%d/%m/%Y}: {len(changes)} student(s)")
    return {"id": str(c.id), "changes": len(changes)}


@router.get("/corrections", summary="Correction requests (the office: all; a teacher: their own)")
async def corrections(state: str = Fix.PENDING, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    if not (_office(user) or Role.TEACHER in user.role_codes):
        raise NotAllowed("This is for teachers and the office.")
    q = select(Correction).order_by(Correction.asked_at.desc()).limit(200)
    if state in Fix.LABELS:
        q = q.where(Correction.state == state)
    if not _office(user):
        q = q.where(Correction.asked_by == user.id)
    items = (await db.execute(q)).scalars().all()
    secs = {sec.id: _label(c, g, sec) for sec, c, g in await _section_rows(db, [Section.id.in_({x.section_id for x in items} or {uuid.UUID(int=0)})])}
    names = {u.id: u.full_name for u in (await db.execute(select(User).where(User.id.in_({x.asked_by for x in items if x.asked_by} | {x.decided_by for x in items if x.decided_by} or {uuid.UUID(int=0)})))).scalars()}
    waiting = (await db.execute(select(func.count()).select_from(Correction).where(Correction.state == Fix.PENDING,
                                                                                   *([] if _office(user) else [Correction.asked_by == user.id])))).scalar_one()
    return {"waiting": waiting, "can_decide": _office(user), "labels": Mark.LABELS, "states": Fix.LABELS,
            "items": [{"id": str(x.id), "section": secs.get(x.section_id, ""), "section_id": str(x.section_id), "on": x.on.isoformat(), "changes": x.changes,
                       "reason": x.reason, "state": x.state, "asked_by": names.get(x.asked_by, "") if x.asked_by else "", "asked_at": x.asked_at.isoformat(),
                       "decided_by": names.get(x.decided_by, "") if x.decided_by else "", "note": x.note} for x in items]}


class DecideIn(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=300)


@router.post("/corrections/{cid}/decide", summary="Approve a correction (the marks change, even in a locked month) or turn it down")
async def decide(cid: uuid.UUID, body: DecideIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require(*OFFICE))) -> dict:
    c = await db.get(Correction, cid)
    if c is None:
        raise NotFound("No such request.")
    if c.state != Fix.PENDING:
        raise ValidationFailed("This request was already decided.")
    if not body.approve and not body.note.strip():
        raise ValidationFailed("Say why it is turned down: the teacher sees it.")
    if body.approve:
        have = {a.student_id: a for a in (await db.execute(select(Attendance).where(Attendance.on == c.on, Attendance.section_id == c.section_id))).scalars()}
        for ch in c.changes:
            sid = uuid.UUID(ch["student_id"])
            a = have.get(sid)
            if a is None:
                db.add(Attendance(student_id=sid, on=c.on, section_id=c.section_id, mark=ch["mark"], note="Correction", marked_by=user.id))
            else:
                a.mark, a.marked_by = ch["mark"], user.id
    c.state, c.decided_by, c.decided_at, c.note = (Fix.APPROVED if body.approve else Fix.REJECTED), user.id, datetime.now(timezone.utc), sv.clean(body.note)
    await record(db, "attendance.correction", actor=user, entity_type="section", entity_id=str(c.section_id), request=request,
                 summary=f"Correction for {c.on:%d/%m/%Y} " + ("approved" if body.approve else "turned down") + f": {len(c.changes)} student(s)")
    return {"ok": True, "state": c.state}


# ---- locking a month
@router.get("/locks", summary="The months whose attendance is locked, and the months that can be locked")
async def locks(db: AsyncSession = Depends(get_db), user: User = Depends(require(*OFFICE))) -> dict:
    cur = await current_session(db)
    have = {lk.month: lk for lk in (await db.execute(select(MonthLock))).scalars()}
    names = {u.id: u.full_name for u in (await db.execute(select(User).where(User.id.in_({lk.locked_by for lk in have.values() if lk.locked_by} or {uuid.UUID(int=0)})))).scalars()}
    months = []
    if cur is not None:
        d = cur.starts_on.replace(day=1)
        today = school_today()
        while d <= min(cur.ends_on, today):
            m = f"{d.year}-{d.month:02d}"
            lk = have.get(m)
            pending = (await db.execute(select(func.count()).select_from(Correction).where(
                Correction.state == Fix.PENDING, Correction.on >= d, Correction.on < (d.replace(day=28) + timedelta(days=4)).replace(day=1)))).scalar_one()
            months.append({"month": m, "locked": lk is not None, "locked_by": names.get(lk.locked_by, "") if lk and lk.locked_by else "",
                           "locked_at": lk.locked_at.isoformat() if lk else None, "past": (d.year, d.month) < (today.year, today.month), "waiting": pending})
            d = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    return {"months": months, "can_change": Role.ADMIN in user.role_codes}


class LockIn(BaseModel):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")


@router.post("/locks", summary="Lock a past month's attendance (school admins)")
async def lock(body: LockIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    start, _ = month_bounds(body.month)
    today = school_today()
    if (start.year, start.month) >= (today.year, today.month):
        raise ValidationFailed("Only a month that has ended can be locked.")
    if await db.get(MonthLock, body.month) is None:
        db.add(MonthLock(month=body.month, locked_by=user.id))
    await record(db, "attendance.lock", actor=user, entity_type="month", entity_id=body.month, request=request, summary=f"Attendance of {body.month} locked")
    return {"ok": True}


@router.delete("/locks/{month}", summary="Unlock a month (school admins)")
async def unlock(month: str, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    lk = await db.get(MonthLock, month)
    if lk is not None:
        await db.delete(lk)
    await record(db, "attendance.lock", actor=user, entity_type="month", entity_id=month, request=request, summary=f"Attendance of {month} unlocked")
    return {"ok": True}
