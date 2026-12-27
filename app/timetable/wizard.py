"""The Timetable page's wizard (11.5), as vist_lms's: 1 Periods & days, 2 Teachers, 3 Periods a week, 4 Free times,
5 Make & publish; and its views: Side by side, What is free, Check clashes. The maker itself is maker.py."""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth.models import Role, User, UserRole
from app.core.db import get_db
from app.core.deps import require
from app.core.errors import NotFound, ValidationFailed
from app.exams.models import Teaching
from app.exams.router import section_subjects
from app.school.models import ClassGroup, SchoolClass, Section, Session, Subject
from app.timetable import maker
from app.timetable.models import DAYS, Period, Slot, SubjectLoad, TeacherBusy, TimetableDraft, TimetableSettings

router = APIRouter(prefix="/api/v1/timetable", tags=["timetable wizard"])
office = require(Role.ADMIN, Role.PRINCIPAL)
admin = require(Role.ADMIN)


# ------------------------------------------------------------------ shared
async def settings_of(db: AsyncSession) -> TimetableSettings:
    s = await db.get(TimetableSettings, 1)
    if s is None:
        s = TimetableSettings(id=1, days="0,1,2,3,4,5", teacher_max_per_day=6, same_subject_per_day=1)
        db.add(s)
        await db.flush()
    return s


def days_of(s: TimetableSettings) -> list[int]:
    return sorted({int(d) for d in s.days.split(",") if d.strip().isdigit() and int(d) < len(DAYS)})


async def _session(db: AsyncSession) -> Session:
    cur = (await db.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    if cur is None:
        raise ValidationFailed("There is no current session yet (School setup).")
    return cur


async def _sections(db: AsyncSession, cur: Session) -> list[tuple[Section, str]]:
    rows = (await db.execute(select(Section, SchoolClass, ClassGroup).join(SchoolClass, SchoolClass.id == Section.class_id)
                             .outerjoin(ClassGroup, ClassGroup.id == Section.group_id).where(Section.session_id == cur.id)
                             .order_by(SchoolClass.position, ClassGroup.position, Section.letter))).all()
    return [(s, f"{c.name}{' ' + g.name if g else ''} - {s.letter}") for s, c, g in rows]


async def _periods(db: AsyncSession) -> list[Period]:
    return list((await db.execute(select(Period).order_by(Period.position, Period.starts))).scalars())


async def _teachers(db: AsyncSession) -> list[User]:
    return list((await db.execute(select(User).join(UserRole, UserRole.user_id == User.id).where(UserRole.role == Role.TEACHER, User.is_active)
                                  .order_by(User.full_name))).scalars().unique())


async def _loads(db: AsyncSession) -> dict:
    return {x.subject_id: x for x in (await db.execute(select(SubjectLoad))).scalars()}


async def _plan(db: AsyncSession, cur: Session) -> list[dict]:
    """Every section of the session with its subjects: teacher and periods a week."""
    loads = await _loads(db)
    teach = {(t.section_id, t.subject_id): t.teacher_id for t in (await db.execute(select(Teaching))).scalars()}
    out = []
    for sec, label in await _sections(db, cur):
        subs = []
        for sub in await section_subjects(db, sec):
            ld = loads.get(sub.id)
            subs.append({"id": sub.id, "name": sub.name, "teacher_id": teach.get((sec.id, sub.id)), "per_week": ld.per_week if ld else 0, "doubles": ld.doubles if ld else 0})
        out.append({"section": sec, "label": label, "subjects": subs})
    return out


def _teaching_periods(periods: list[Period]) -> int:
    return sum(1 for p in periods if not p.is_break)


# ------------------------------------------------------------------ the wizard's state (the step badges)
@router.get("/wizard", summary="Where the wizard stands: the rules, and what each step still needs")
async def wizard(db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    st = await settings_of(db)
    periods = await _periods(db)
    cur = await _session(db)
    plan = await _plan(db, cur)
    week = len(days_of(st)) * _teaching_periods(periods)
    no_teacher = sum(1 for s in plan for x in s["subjects"] if x["per_week"] and not x["teacher_id"])
    no_load = sum(1 for s in plan for x in s["subjects"] if not x["per_week"])
    over = [s["label"] for s in plan if sum(x["per_week"] for x in s["subjects"]) > week]
    draft = (await db.execute(select(TimetableDraft).where(TimetableDraft.session_id == cur.id, TimetableDraft.published_at.is_(None))
                              .order_by(TimetableDraft.made_at.desc()).limit(1))).scalar_one_or_none()
    busy = (await db.execute(select(TeacherBusy))).scalars().all()
    return {"days": days_of(st), "day_names": list(DAYS), "teacher_max_per_day": st.teacher_max_per_day, "same_subject_per_day": st.same_subject_per_day,
            "teaching_periods": _teaching_periods(periods), "week": week, "sections": len(plan),
            "steps": {"periods": "ok" if week else "todo", "workload": "ok" if plan and not no_teacher else "todo",
                      "loads": "ok" if plan and not no_load and not over else "todo", "busy": len({b.teacher_id for b in busy}),
                      "draft": "ready" if draft else ""},
            "no_teacher": no_teacher, "no_load": no_load, "over_week": over, "draft_id": str(draft.id) if draft else None,
            "can_change": Role.ADMIN in user.role_codes}


class SettingsIn(BaseModel):
    days: list[int] = Field(min_length=1, max_length=6)
    teacher_max_per_day: int = Field(ge=0, le=12)
    same_subject_per_day: int = Field(ge=1, le=4)


@router.put("/settings", summary="The school days, the most lessons a teacher has in a day, and the most periods of a subject in a day")
async def set_settings(body: SettingsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    if any(d < 0 or d >= len(DAYS) for d in body.days):
        raise ValidationFailed("Choose the school days from Monday to Saturday.")
    st = await settings_of(db)
    st.days = ",".join(str(d) for d in sorted(set(body.days)))
    st.teacher_max_per_day, st.same_subject_per_day = body.teacher_max_per_day, body.same_subject_per_day
    await record(db, "timetable.settings", actor=user, entity_type="timetable", entity_id="1", request=request,
                 summary=f"Timetable rules: {', '.join(DAYS[d] for d in days_of(st))}; a teacher at most {st.teacher_max_per_day or 'any'} a day")
    return {"ok": True}


# ------------------------------------------------------------------ 2 Teachers: who teaches what, and each teacher's load
@router.get("/workload", summary="Each section's subjects with teacher and periods a week; each teacher's lessons a week")
async def workload(db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    st = await settings_of(db)
    cur = await _session(db)
    plan = await _plan(db, cur)
    week = len(days_of(st)) * _teaching_periods(await _periods(db))
    teachers = await _teachers(db)
    busy: dict = {}
    for b in (await db.execute(select(TeacherBusy))).scalars():
        busy[b.teacher_id] = busy.get(b.teacher_id, 0) + 1
    load: dict = {}
    for s in plan:
        for x in s["subjects"]:
            if x["teacher_id"]:
                t = load.setdefault(x["teacher_id"], {"lessons": 0, "sections": set()})
                t["lessons"] += x["per_week"]
                t["sections"].add(s["section"].id)
    cap = st.teacher_max_per_day * len(days_of(st)) if st.teacher_max_per_day else week
    return {"week": week, "teachers": [{"id": str(t.id), "name": t.full_name, "lessons": load.get(t.id, {}).get("lessons", 0),
                                        "sections": len(load.get(t.id, {}).get("sections", ())), "busy": busy.get(t.id, 0),
                                        "can_take": min(cap, week - busy.get(t.id, 0))} for t in teachers],
            "sections": [{"id": str(s["section"].id), "label": s["label"], "total": sum(x["per_week"] for x in s["subjects"]),
                          "subjects": [{"id": str(x["id"]), "name": x["name"], "teacher_id": str(x["teacher_id"]) if x["teacher_id"] else None,
                                        "per_week": x["per_week"], "doubles": x["doubles"]} for x in s["subjects"]]} for s in plan],
            "can_change": Role.ADMIN in user.role_codes}


# ------------------------------------------------------------------ 3 Periods a week (for each class, the same in all its sections)
@router.get("/loads", summary="Each class's subjects with periods a week and double periods")
async def loads(db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    st = await settings_of(db)
    cur = await _session(db)
    week = len(days_of(st)) * _teaching_periods(await _periods(db))
    seen: dict = {}
    for s in await _plan(db, cur):
        sec = s["section"]
        k = (sec.class_id, sec.group_id)
        if k in seen:
            seen[k]["sections"] += 1
            continue
        seen[k] = {"label": s["label"].rsplit(" - ", 1)[0], "sections": 1, "total": sum(x["per_week"] for x in s["subjects"]),
                   "subjects": [{"id": str(x["id"]), "name": x["name"], "per_week": x["per_week"], "doubles": x["doubles"]} for x in s["subjects"]]}
    return {"week": week, "classes": list(seen.values()), "can_change": Role.ADMIN in user.role_codes}


class LoadIn(BaseModel):
    subject_id: uuid.UUID
    per_week: int = Field(ge=0, le=20)
    doubles: int = Field(default=0, ge=0, le=10)


class LoadsIn(BaseModel):
    items: list[LoadIn] = Field(max_length=500)


@router.put("/loads", summary="Save subjects' periods a week (only the ones sent change)")
async def set_loads(body: LoadsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    changed = 0
    for it in body.items:
        if it.doubles * 2 > it.per_week:
            sub = await db.get(Subject, it.subject_id)
            raise ValidationFailed(f"{sub.name if sub else 'A subject'}: {it.doubles} double periods need at least {it.doubles * 2} periods a week.")
        if await db.get(Subject, it.subject_id) is None:
            raise NotFound("That subject is not there.")
        ld = await db.get(SubjectLoad, it.subject_id)
        if ld is None:
            ld = SubjectLoad(subject_id=it.subject_id, per_week=0, doubles=0)
            db.add(ld)
        if (ld.per_week, ld.doubles) != (it.per_week, it.doubles):
            ld.per_week, ld.doubles = it.per_week, it.doubles
            changed += 1
    if changed:
        await record(db, "timetable.loads", actor=user, entity_type="timetable", entity_id="loads", request=request, summary=f"Periods a week changed for {changed} subjects")
    return {"changed": changed}


# ------------------------------------------------------------------ 4 Free times: periods a teacher cannot teach
@router.get("/busy", summary="The periods one teacher cannot teach")
async def busy(teacher_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    rows = (await db.execute(select(TeacherBusy).where(TeacherBusy.teacher_id == teacher_id))).scalars().all()
    return {"cells": [{"weekday": b.weekday, "period_id": str(b.period_id)} for b in rows]}


class Cell(BaseModel):
    weekday: int = Field(ge=0, le=5)
    period_id: uuid.UUID


class BusyIn(BaseModel):
    teacher_id: uuid.UUID
    cells: list[Cell] = Field(max_length=120)


@router.put("/busy", summary="Set the periods one teacher cannot teach (all of them; the rest are free)")
async def set_busy(body: BusyIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    t = await db.get(User, body.teacher_id)
    if t is None or Role.TEACHER not in t.role_codes:
        raise NotFound("That teacher is not there.")
    ok = {p.id for p in await _periods(db) if not p.is_break}
    await db.execute(delete(TeacherBusy).where(TeacherBusy.teacher_id == t.id))
    cells = {(c.weekday, c.period_id) for c in body.cells if c.period_id in ok}
    for d, p in cells:
        db.add(TeacherBusy(teacher_id=t.id, weekday=d, period_id=p))
    await record(db, "timetable.busy", actor=user, entity_type="user", entity_id=str(t.id), request=request, summary=f"{t.full_name}: {len(cells)} busy periods a week")
    return {"busy": len(cells)}


# ------------------------------------------------------------------ 5 Make & publish
class MakeIn(BaseModel):
    section_ids: list[uuid.UUID] = Field(default_factory=list, max_length=300)      # empty = every section


@router.post("/drafts", summary="Make a draft timetable for some or all sections (the published one stays until it is published)")
async def make_draft(body: MakeIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    st = await settings_of(db)
    cur = await _session(db)
    days = days_of(st)
    periods = await _periods(db)
    if not _teaching_periods(periods):
        raise ValidationFailed("Set the periods first (step 1).")
    plan = await _plan(db, cur)
    chosen = set(body.section_ids) or {s["section"].id for s in plan}
    # only sections with periods a week set: the others keep their week as it is (publishing never empties them)
    plan = [s for s in plan if s["section"].id in chosen and any(x["per_week"] for x in s["subjects"])]
    if not plan:
        raise ValidationFailed("No chosen section has periods a week set yet (step 3).")
    lessons, meta = [], []
    for s in plan:
        for x in s["subjects"]:
            if x["per_week"]:
                lessons.append(maker.Lesson(s["section"].id, x["id"], x["teacher_id"], x["per_week"], x["doubles"]))
                meta.append((s["label"], x["name"]))
    # a teacher is busy when marked busy, and when teaching a section this draft leaves as it is
    busy = {(b.teacher_id, b.weekday, b.period_id) for b in (await db.execute(select(TeacherBusy))).scalars()}
    others = (await db.execute(select(Slot).join(Section, Section.id == Slot.section_id)
                               .where(Section.session_id == cur.id, Slot.section_id.not_in(chosen), Slot.teacher_id.is_not(None)))).scalars().all()
    busy |= {(o.teacher_id, o.weekday, o.period_id) for o in others if o.teacher_id}
    order = [(p.id, p.is_break) for p in periods]
    res = await asyncio.to_thread(maker.make, days, order, lessons, busy=busy, teacher_max_per_day=st.teacher_max_per_day,
                                  same_subject_per_day=st.same_subject_per_day, seconds=4.0)
    names = {t.id: t.full_name for t in await _teachers(db)}
    await db.execute(delete(TimetableDraft).where(TimetableDraft.session_id == cur.id, TimetableDraft.published_at.is_(None)))
    d = TimetableDraft(session_id=cur.id, sections=[str(s["section"].id) for s in plan], made_by=user.id,
                       slots=[{"section_id": str(a), "weekday": b, "period_id": str(c), "subject_id": str(e), "teacher_id": str(f) if f else None} for a, b, c, e, f in res.slots],
                       unplaced=[{"section": meta[u["lesson"]][0], "subject": meta[u["lesson"]][1], "teacher": names.get(lessons[u["lesson"]].teacher, ""),
                                  "missing": u["missing"], "why": u["why"]} for u in res.unplaced])
    db.add(d)
    await db.flush()
    no_teacher = sorted({f"{meta[i][1]} in {meta[i][0]}" for i, le in enumerate(lessons) if le.teacher is None})
    await record(db, "timetable.draft", actor=user, entity_type="timetable", entity_id=str(d.id), request=request,
                 summary=f"Timetable draft for {len(plan)} sections: {len(res.slots)} periods placed, {res.missing} left out")
    return {"id": str(d.id), "placed": len(res.slots), "missing": res.missing, "tries": res.tries, "no_teacher": no_teacher}


async def _draft(db: AsyncSession, draft_id: uuid.UUID) -> TimetableDraft:
    d = await db.get(TimetableDraft, draft_id)
    if d is None or d.published_at is not None:
        raise NotFound("That draft is not there (published or thrown away).")
    return d


@router.get("/drafts/{draft_id}", summary="A draft: every section's week as it would be, and what was left out")
async def draft(draft_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    d = await _draft(db, draft_id)
    cur = await _session(db)
    labels = {str(s.id): lab for s, lab in await _sections(db, cur)}
    subs = {str(s.id): s.name for s in (await db.execute(select(Subject))).scalars()}
    names = {str(t.id): t.full_name for t in await _teachers(db)}
    who = await db.get(User, d.made_by) if d.made_by else None
    maker_name = who.full_name if who else ""
    return {"id": str(d.id), "made_at": d.made_at.isoformat(), "made_by": maker_name, "unplaced": d.unplaced,
            "sections": [{"id": s, "label": labels.get(s, "")} for s in d.sections if s in labels],
            "slots": [{**x, "subject": subs.get(x["subject_id"], ""), "teacher": names.get(x["teacher_id"] or "", "")} for x in d.slots],
            **await _grid_frame(db)}


@router.post("/drafts/{draft_id}/publish", summary="Publish a draft: its sections' weeks are replaced by it")
async def publish(draft_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    d = await _draft(db, draft_id)
    ids = [uuid.UUID(s) for s in d.sections]
    live_subjects = {s.id for s in (await db.execute(select(Subject))).scalars()}
    live_periods = {p.id for p in await _periods(db) if not p.is_break}
    await db.execute(delete(Slot).where(Slot.section_id.in_(ids)))
    n = 0
    for x in d.slots:
        sub, per = uuid.UUID(x["subject_id"]), uuid.UUID(x["period_id"])
        if sub in live_subjects and per in live_periods:          # a subject or period removed since the draft was made is skipped
            db.add(Slot(section_id=uuid.UUID(x["section_id"]), weekday=x["weekday"], period_id=per, subject_id=sub,
                        teacher_id=uuid.UUID(x["teacher_id"]) if x["teacher_id"] else None))
            n += 1
    d.published_at = datetime.now(timezone.utc)
    await record(db, "timetable.publish", actor=user, entity_type="timetable", entity_id=str(d.id), request=request,
                 summary=f"Timetable published for {len(ids)} sections ({n} periods)")
    return {"sections": len(ids), "periods": n}


@router.delete("/drafts/{draft_id}", summary="Throw a draft away (the published timetable stays as it is)")
async def throw_away(draft_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    d = await _draft(db, draft_id)
    await db.delete(d)
    return {"ok": True}


# ------------------------------------------------------------------ the views
async def _grid_frame(db: AsyncSession) -> dict:
    st = await settings_of(db)
    return {"days": [{"n": d, "name": DAYS[d]} for d in days_of(st)],
            "periods": [{"id": str(p.id), "name": p.name, "starts": p.starts.strftime("%H:%M"), "ends": p.ends.strftime("%H:%M"), "is_break": p.is_break} for p in await _periods(db)]}


@router.get("/day", summary="Side by side: every section's lessons on one day")
async def side_by_side(weekday: int = 0, db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    cur = await _session(db)
    secs = await _sections(db, cur)
    rows = (await db.execute(select(Slot, Subject).join(Subject, Subject.id == Slot.subject_id).where(Slot.weekday == weekday,
                             Slot.section_id.in_([s.id for s, _ in secs] or [uuid.UUID(int=0)])))).all()
    names = {t.id: t.full_name for t in await _teachers(db)}
    at = {(s.section_id, s.period_id): {"subject": sub.name, "teacher": names.get(s.teacher_id, "") if s.teacher_id else ""} for s, sub in rows}
    frame = await _grid_frame(db)
    return {**frame, "weekday": weekday, "sections": [{"id": str(s.id), "label": lab, "cells": [at.get((s.id, uuid.UUID(p["id"]))) for p in frame["periods"]]} for s, lab in secs]}


@router.get("/free", summary="What is free in one period of one day: teachers with no lesson (and not busy), sections with no lesson")
async def free(weekday: int, period_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    cur = await _session(db)
    secs = await _sections(db, cur)
    slots = (await db.execute(select(Slot).where(Slot.weekday == weekday, Slot.period_id == period_id,
                              Slot.section_id.in_([s.id for s, _ in secs] or [uuid.UUID(int=0)])))).scalars().all()
    teaching = {s.teacher_id for s in slots}
    busy = {b.teacher_id for b in (await db.execute(select(TeacherBusy).where(TeacherBusy.weekday == weekday, TeacherBusy.period_id == period_id))).scalars()}
    day_count: dict = {}
    for s in (await db.execute(select(Slot).where(Slot.weekday == weekday))).scalars():
        if s.teacher_id:
            day_count[s.teacher_id] = day_count.get(s.teacher_id, 0) + 1
    taken = {s.section_id for s in slots}
    return {"teachers": [{"id": str(t.id), "name": t.full_name, "lessons_today": day_count.get(t.id, 0)} for t in await _teachers(db) if t.id not in teaching and t.id not in busy],
            "busy": len(busy), "sections": [lab for s, lab in secs if s.id not in taken]}


@router.get("/clashes", summary="Check the published timetable: double bookings, busy periods, too many a day, and subjects with more or fewer periods than set")
async def clashes(db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    st = await settings_of(db)
    cur = await _session(db)
    secs = dict((s.id, lab) for s, lab in await _sections(db, cur))
    slots = (await db.execute(select(Slot).where(Slot.section_id.in_(list(secs) or [uuid.UUID(int=0)])))).scalars().all()
    names = {t.id: t.full_name for t in await _teachers(db)}
    pname = {p.id: p.name for p in await _periods(db)}
    subs = {s.id: s.name for s in (await db.execute(select(Subject))).scalars()}
    busy = {(b.teacher_id, b.weekday, b.period_id) for b in (await db.execute(select(TeacherBusy))).scalars()}
    teach = {(t.section_id, t.subject_id): t.teacher_id for t in (await db.execute(select(Teaching))).scalars()}
    out: list[dict] = []
    at: dict = {}
    per_day: dict = {}
    count: dict = {}
    for s in slots:
        when = f"{DAYS[s.weekday]}, period {pname.get(s.period_id, '?')}"
        count[(s.section_id, s.subject_id)] = count.get((s.section_id, s.subject_id), 0) + 1
        if s.teacher_id:
            k = (s.teacher_id, s.weekday, s.period_id)
            if k in at:
                out.append({"kind": "double", "text": f"{names.get(s.teacher_id, 'A teacher')} is in {secs[at[k]]} and {secs[s.section_id]} at once ({when})."})
            at[k] = s.section_id
            if k in busy:
                out.append({"kind": "busy", "text": f"{names.get(s.teacher_id, 'A teacher')} teaches {secs[s.section_id]} in a period marked busy ({when})."})
            per_day[(s.teacher_id, s.weekday)] = per_day.get((s.teacher_id, s.weekday), 0) + 1
            if teach.get((s.section_id, s.subject_id)) not in (None, s.teacher_id):
                out.append({"kind": "teacher", "text": f"{subs.get(s.subject_id, '')} in {secs[s.section_id]} ({when}) has {names.get(s.teacher_id, '')}, but its subject teacher is {names.get(teach[(s.section_id, s.subject_id)], 'someone else')}."})
        if s.weekday not in days_of(st):
            out.append({"kind": "day", "text": f"{secs[s.section_id]} has {subs.get(s.subject_id, '')} on {DAYS[s.weekday]}, which is not a school day."})
    if st.teacher_max_per_day:
        for (t, d), n in per_day.items():
            if n > st.teacher_max_per_day:
                out.append({"kind": "day_load", "text": f"{names.get(t, 'A teacher')} has {n} lessons on {DAYS[d]} (at most {st.teacher_max_per_day})."})
    for row in await _plan(db, cur):
        for x in row["subjects"]:
            have = count.get((row["section"].id, x["id"]), 0)
            if x["per_week"] and have != x["per_week"]:
                out.append({"kind": "count", "text": f"{x['name']} in {row['label']}: {have} periods a week, {x['per_week']} set."})
    return {"items": out, "count": len(out)}
