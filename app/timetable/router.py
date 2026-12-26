"""Timetable and diary (Phase 4b): the periods, each section's week, a teacher's own week, and the daily diary."""
from __future__ import annotations

import uuid
from datetime import date, time

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth.models import Role, User
from app.core.db import get_db
from app.core.deps import ready_user, require
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.exams.models import Teaching
from app.exams.router import section_subjects
from app.school.models import ClassGroup, SchoolClass, Section, Session, Subject
from app.students import service as sv
from app.students.models import Student
from app.students.router import today as school_today
from app.timetable.models import DAYS, DiaryEntry, Period, Slot

router = APIRouter(prefix="/api/v1", tags=["timetable and diary"])
admin = require(Role.ADMIN)
OFFICE = (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD)


def _office(user: User) -> bool:
    return bool(set(OFFICE) & set(user.role_codes))


def _hm(t: time) -> str:
    return t.strftime("%H:%M")


async def _periods(db: AsyncSession) -> list[Period]:
    return list((await db.execute(select(Period).order_by(Period.position, Period.starts))).scalars())


async def _label(db: AsyncSession, sec: Section) -> str:
    c = await db.get(SchoolClass, sec.class_id)
    g = await db.get(ClassGroup, sec.group_id) if sec.group_id else None
    return f"{c.name if c else ''}{' ' + g.name if g else ''} - {sec.letter}"


async def _current(db: AsyncSession) -> Session | None:
    return (await db.execute(select(Session).where(Session.is_current))).scalar_one_or_none()


# ------------------------------------------------------------------ periods
@router.get("/timetable/periods", summary="The school's periods, in order")
async def periods(db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    return {"periods": [{"id": str(p.id), "name": p.name, "starts": _hm(p.starts), "ends": _hm(p.ends), "is_break": p.is_break} for p in await _periods(db)],
            "days": DAYS, "can_change": Role.ADMIN in user.role_codes}


class PeriodIn(BaseModel):
    id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=30)
    starts: time
    ends: time
    is_break: bool = False


class PeriodsIn(BaseModel):
    periods: list[PeriodIn] = Field(max_length=16)


@router.put("/timetable/periods", summary="Set the periods (in the order given; one that is left out is removed, with its lessons)")
async def set_periods(body: PeriodsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    rows = sorted(body.periods, key=lambda p: p.starts)
    for a, b in zip(rows, rows[1:]):
        if b.starts < a.ends:
            raise ValidationFailed(f"{a.name} and {b.name} overlap.")
    for p in rows:
        if p.ends <= p.starts:
            raise ValidationFailed(f"{p.name} ends before it starts.")
    have = {p.id: p for p in await _periods(db)}
    keep = set()
    for i, p in enumerate(rows):
        row = have.get(p.id) if p.id else None
        if row is None:
            row = Period(name=sv.clean(p.name), starts=p.starts, ends=p.ends, is_break=p.is_break, position=i)
            db.add(row)
        else:
            row.name, row.starts, row.ends, row.is_break, row.position = sv.clean(p.name), p.starts, p.ends, p.is_break, i
        await db.flush()
        keep.add(row.id)
    for pid, row in have.items():
        if pid not in keep:
            await db.delete(row)
    await db.execute(delete(Slot).where(Slot.period_id.in_(select(Period.id).where(Period.is_break))))
    await record(db, "timetable.periods", actor=user, entity_type="periods", entity_id="", request=request,
                 summary="Periods: " + ", ".join(f"{p.name} {p.starts.strftime('%H:%M')}" for p in rows))
    return {"ok": True}


# ------------------------------------------------------------------ a section's week
def _grid_out(periods: list[Period], slots, names: dict) -> list[dict]:
    at = {(s.weekday, s.period_id): (s, sub) for s, sub in slots}
    out = []
    for p in periods:
        cells = []
        for d in range(len(DAYS)):
            s_sub = at.get((d, p.id))
            cells.append(None if s_sub is None else {"subject_id": str(s_sub[1].id), "subject": s_sub[1].name,
                                                     "teacher_id": str(s_sub[0].teacher_id) if s_sub[0].teacher_id else None,
                                                     "teacher": names.get(s_sub[0].teacher_id, ""), "section": names.get(("sec", s_sub[0].section_id), "")})
        out.append({"id": str(p.id), "name": p.name, "starts": _hm(p.starts), "ends": _hm(p.ends), "is_break": p.is_break, "cells": cells})
    return out


async def _teacher_names(db: AsyncSession, ids: set) -> dict:
    return {u.id: u.full_name for u in (await db.execute(select(User).where(User.id.in_(ids or {uuid.UUID(int=0)})))).scalars()}


async def _can_see_section(db: AsyncSession, user: User, sec: Section) -> bool:
    if _office(user) and (sv.in_scope(user, sec.campus_id) or Role.ADMIN in user.role_codes or Role.PRINCIPAL in user.role_codes):
        return True
    if Role.TEACHER in user.role_codes:
        return True                      # teachers may look at any section's week (to find a colleague)
    from app.messages.service import my_children
    return any(k.section_id == sec.id for k in await my_children(db, user))


@router.get("/timetable/sections/{section_id}", summary="A section's week")
async def section_week(section_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    sec = await db.get(Section, section_id)
    if sec is None or not await _can_see_section(db, user, sec):
        raise NotFound("That section is not there.")
    slots = (await db.execute(select(Slot, Subject).join(Subject, Subject.id == Slot.subject_id).where(Slot.section_id == sec.id))).all()
    names = await _teacher_names(db, {s.teacher_id for s, _ in slots if s.teacher_id})
    subs = await section_subjects(db, sec)
    teach = {t.subject_id: t.teacher_id for t in (await db.execute(select(Teaching).where(Teaching.section_id == sec.id))).scalars()}
    tnames = await _teacher_names(db, set(teach.values()))
    return {"section": await _label(db, sec), "days": DAYS, "rows": _grid_out(await _periods(db), slots, names),
            "subjects": [{"id": str(s.id), "name": s.name, "teacher_id": str(teach[s.id]) if s.id in teach else None, "teacher": tnames.get(teach.get(s.id), "")} for s in subs],
            "can_change": Role.ADMIN in user.role_codes}


class SlotIn(BaseModel):
    weekday: int = Field(ge=0, le=5)
    period_id: uuid.UUID
    subject_id: uuid.UUID | None = None          # empty = a free period
    teacher_id: uuid.UUID | None = None          # empty = the subject's teacher in this section


@router.put("/timetable/sections/{section_id}", summary="Put a subject (and its teacher) in a period, or free it")
async def set_slot(section_id: uuid.UUID, body: SlotIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    sec, p = await db.get(Section, section_id), await db.get(Period, body.period_id)
    if sec is None or p is None:
        raise NotFound("That section or period is not there.")
    if p.is_break:
        raise ValidationFailed("No lessons in a break.")
    await db.execute(delete(Slot).where(Slot.section_id == sec.id, Slot.weekday == body.weekday, Slot.period_id == p.id))
    if body.subject_id is None:
        return {"ok": True}
    sub = await db.get(Subject, body.subject_id)
    if sub is None or sub.class_id != sec.class_id or (sub.group_id and sub.group_id != sec.group_id):
        raise ValidationFailed("That subject is not taught in this section.")
    teacher = body.teacher_id
    if teacher is None:
        t = await db.get(Teaching, (sec.id, sub.id))
        teacher = t.teacher_id if t else None
    if teacher:
        clash = (await db.execute(select(Slot, Section).join(Section, Section.id == Slot.section_id)
                                  .where(Slot.teacher_id == teacher, Slot.weekday == body.weekday, Slot.period_id == p.id, Section.session_id == sec.session_id))).first()
        if clash:
            who = await db.get(User, teacher)
            raise Conflict(f"{who.full_name if who else 'That teacher'} already teaches {await _label(db, clash[1])} then ({DAYS[body.weekday]}, period {p.name}).")
    db.add(Slot(section_id=sec.id, weekday=body.weekday, period_id=p.id, subject_id=sub.id, teacher_id=teacher))
    await record(db, "timetable.slot", actor=user, entity_type="section", entity_id=str(sec.id), request=request,
                 summary=f"Timetable {await _label(db, sec)}: {DAYS[body.weekday]} period {p.name} = {sub.name}")
    return {"ok": True}


@router.get("/timetable/me", summary="A teacher's own week (every section they teach)")
async def my_week(db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    cur = await _current(db)
    slots = (await db.execute(select(Slot, Subject).join(Subject, Subject.id == Slot.subject_id).join(Section, Section.id == Slot.section_id)
                              .where(Slot.teacher_id == user.id, Section.session_id == (cur.id if cur else uuid.UUID(int=0))))).all()
    names: dict = {}
    for s, _ in slots:
        sec = await db.get(Section, s.section_id)
        if sec:
            names[("sec", s.section_id)] = await _label(db, sec)
    today = school_today().weekday()
    return {"days": DAYS, "rows": _grid_out(await _periods(db), slots, names), "today": today if today < 6 else None, "lessons": len(slots)}


# ------------------------------------------------------------------ the diary
async def _can_write(db: AsyncSession, user: User, sec: Section, subject_id: uuid.UUID | None) -> bool:
    if _office(user) or sec.class_teacher_id == user.id:
        return True
    if subject_id is None:
        return False
    t = await db.get(Teaching, (sec.id, subject_id))
    return t is not None and t.teacher_id == user.id


@router.get("/diary/sections", summary="The sections whose diary this person writes")
async def diary_sections(db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    cur = await _current(db)
    q = select(Section).where(Section.session_id == (cur.id if cur else uuid.UUID(int=0)))
    if not _office(user):
        q = q.where(or_(Section.class_teacher_id == user.id, Section.id.in_(select(Teaching.section_id).where(Teaching.teacher_id == user.id))))
    secs = (await db.execute(q.join(SchoolClass, SchoolClass.id == Section.class_id).order_by(SchoolClass.position, Section.letter))).scalars().all()
    return {"sections": [{"id": str(s.id), "label": await _label(db, s)} for s in secs if not sv.campus_scope(user) or s.campus_id in (sv.campus_scope(user) or set())]}


async def _entries(db: AsyncSession, section_ids: list[uuid.UUID], on: date) -> list[dict]:
    rows = (await db.execute(select(DiaryEntry, Subject).outerjoin(Subject, Subject.id == DiaryEntry.subject_id)
                             .where(DiaryEntry.section_id.in_(section_ids or [uuid.UUID(int=0)]), DiaryEntry.on == on).order_by(Subject.position.nulls_first()))).all()
    names = await _teacher_names(db, {d.written_by for d, _ in rows if d.written_by})
    return [{"id": str(d.id), "section_id": str(d.section_id), "subject_id": str(d.subject_id) if d.subject_id else None, "subject": sub.name if sub else "Note for the day",
             "text": d.text, "by": names.get(d.written_by, ""), "at": d.written_at.isoformat()} for d, sub in rows]


@router.get("/diary", summary="A section's diary on a day, with the subjects that can be written")
async def diary(section_id: uuid.UUID, on: date | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    sec = await db.get(Section, section_id)
    if sec is None or not await _can_see_section(db, user, sec):
        raise NotFound("That section is not there.")
    on = on or school_today()
    subs = [s for s in await section_subjects(db, sec) if await _can_write(db, user, sec, s.id)]
    return {"section": await _label(db, sec), "on": on.isoformat(), "entries": await _entries(db, [sec.id], on),
            "can_write": [{"id": str(s.id), "name": s.name} for s in subs], "can_note": await _can_write(db, user, sec, None)}


class DiaryIn(BaseModel):
    section_id: uuid.UUID
    on: date
    subject_id: uuid.UUID | None = None
    text: str = Field(min_length=2, max_length=2000)


@router.post("/diary", summary="Write (or rewrite) a subject's diary for a day")
async def write_diary(body: DiaryIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    sec = await db.get(Section, body.section_id)
    if sec is None or not await _can_write(db, user, sec, body.subject_id):
        raise NotFound("That section is not there, or its diary for that subject is not yours to write.")
    if body.on > school_today():
        raise ValidationFailed("The diary is written on the day, not ahead.")
    row = (await db.execute(select(DiaryEntry).where(DiaryEntry.section_id == sec.id, DiaryEntry.on == body.on,
                                                     DiaryEntry.subject_id.is_(None) if body.subject_id is None else DiaryEntry.subject_id == body.subject_id))).scalar_one_or_none()
    if row is None:
        row = DiaryEntry(section_id=sec.id, on=body.on, subject_id=body.subject_id, text=body.text.strip(), written_by=user.id)
        db.add(row)
    else:
        row.text, row.written_by = body.text.strip(), user.id
    await db.flush()
    await record(db, "diary.write", actor=user, entity_type="section", entity_id=str(sec.id), request=request,
                 summary=f"Diary {await _label(db, sec)} {body.on.strftime('%d/%m/%Y')}")
    return {"id": str(row.id)}


@router.delete("/diary/{entry_id}", summary="Remove a diary entry")
async def remove_diary(entry_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    d = await db.get(DiaryEntry, entry_id)
    sec = await db.get(Section, d.section_id) if d else None
    if d is None or sec is None or not (d.written_by == user.id or _office(user)):
        raise NotFound("That entry is not there.")
    await db.delete(d)
    return {"ok": True}


@router.get("/diary-mine", summary="A parent's or student's diary and timetable for each child")
async def mine(on: date | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    from app.messages.service import my_children
    on = on or school_today()
    out = []
    for k in await my_children(db, user):
        if not k.section_id:
            continue
        sec = await db.get(Section, k.section_id)
        out.append({"student_id": str(k.id), "name": k.full_name, "section_id": str(k.section_id), "section": await _label(db, sec) if sec else "",
                    "entries": await _entries(db, [k.section_id], on)})
    return {"on": on.isoformat(), "children": out}


async def child_diary_count(db: AsyncSession, s: Student) -> int:
    return len(await _entries(db, [s.section_id], school_today())) if s.section_id else 0



async def lessons_today(db: AsyncSession, user: User) -> list[dict]:
    """A teacher's lessons today, in period order: for the home page."""
    day = school_today().weekday()
    cur = await _current(db)
    if day > 5 or cur is None:
        return []
    rows = (await db.execute(select(Slot, Subject, Period).join(Subject, Subject.id == Slot.subject_id).join(Period, Period.id == Slot.period_id)
                             .join(Section, Section.id == Slot.section_id)
                             .where(Slot.teacher_id == user.id, Slot.weekday == day, Section.session_id == cur.id).order_by(Period.position))).all()
    out = []
    for sl, sub, p in rows:
        sec = await db.get(Section, sl.section_id)
        out.append({"period": p.name, "starts": p.starts.strftime("%H:%M"), "ends": p.ends.strftime("%H:%M"), "subject": sub.name,
                    "section": await _label(db, sec) if sec else "", "section_id": str(sl.section_id)})
    return out
