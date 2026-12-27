"""Exams and report cards (Phase 4): subject teachers, exams and their papers, marks entry, results (grade and position in the
section), the class teacher's remarks, publishing, and report cards for the office, teachers, parents and students."""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth.models import Role, User, UserRole
from app.core.db import get_db
from app.core.deps import ready_user, require
from app.core.errors import Conflict, NotAllowed, NotFound, ValidationFailed
from app.exams.models import DEFAULT_SCALE, Exam, ExamMark, ExamSettings, ExamState as ES, Paper, Remark, Teaching
from app.school.models import ClassGroup, School, SchoolClass, Section, Session, Subject
from app.students import service as sv
from app.students.models import Family, Status, Student

router = APIRouter(prefix="/api/v1", tags=["exams"])
admin = require(Role.ADMIN)
OFFICE = (Role.ADMIN, Role.PRINCIPAL)


def _office(user: User) -> bool:
    return bool(set(OFFICE) & set(user.role_codes))


def _label(c: SchoolClass, g: ClassGroup | None, s: Section) -> str:
    return f"{c.name}{' ' + g.name if g else ''} - {s.letter}"


async def _current(db: AsyncSession) -> Session | None:
    return (await db.execute(select(Session).where(Session.is_current))).scalar_one_or_none()


async def section_subjects(db: AsyncSession, sec: Section) -> list[Subject]:
    return list((await db.execute(select(Subject).where(Subject.class_id == sec.class_id, or_(Subject.group_id.is_(None), Subject.group_id == sec.group_id))
                                  .order_by(Subject.position, Subject.name))).scalars())


async def scale(db: AsyncSession) -> list[dict]:
    s = await db.get(ExamSettings, 1)
    return s.scale if s and s.scale else DEFAULT_SCALE


def grade_of(pct: float | None, sc: list[dict]) -> str:
    if pct is None:
        return "-"
    for row in sorted(sc, key=lambda r: -r["min"]):
        if pct >= row["min"]:
            return row["grade"]
    return sc[-1]["grade"] if sc else "-"


# ------------------------------------------------------------------ subject teachers
@router.get("/teaching", summary="A section's subjects and who teaches each (or every section's, for the overview)")
async def teaching(section_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require(*OFFICE))) -> dict:
    sec = await db.get(Section, section_id)
    if sec is None:
        raise NotFound("That section is not there.")
    subs = await section_subjects(db, sec)
    have = {t.subject_id: t.teacher_id for t in (await db.execute(select(Teaching).where(Teaching.section_id == sec.id))).scalars()}
    teachers = (await db.execute(select(User).join(UserRole, UserRole.user_id == User.id).where(UserRole.role == Role.TEACHER, User.is_active)
                                 .order_by(User.full_name))).scalars().unique().all()
    return {"subjects": [{"id": str(s.id), "name": s.name, "teacher_id": str(have[s.id]) if s.id in have else None} for s in subs],
            "teachers": [{"id": str(t.id), "name": t.full_name} for t in teachers], "class_teacher_id": str(sec.class_teacher_id) if sec.class_teacher_id else None,
            "can_change": Role.ADMIN in user.role_codes}


class TeachingIn(BaseModel):
    section_id: uuid.UUID
    subject_id: uuid.UUID
    teacher_id: uuid.UUID | None = None


@router.put("/teaching", summary="Choose (or clear) who teaches a subject in a section")
async def set_teaching(body: TeachingIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    sec, sub = await db.get(Section, body.section_id), await db.get(Subject, body.subject_id)
    if sec is None or sub is None or sub.class_id != sec.class_id:
        raise NotFound("That subject is not taught in that section.")
    await db.execute(delete(Teaching).where(Teaching.section_id == sec.id, Teaching.subject_id == sub.id))
    name = "nobody"
    if body.teacher_id:
        t = await db.get(User, body.teacher_id)
        if t is None or Role.TEACHER not in t.role_codes:
            raise ValidationFailed("Choose a teacher.")
        db.add(Teaching(section_id=sec.id, subject_id=sub.id, teacher_id=t.id))
        name = t.full_name
    await record(db, "exams.teaching", actor=user, entity_type="section", entity_id=str(sec.id), request=request, summary=f"{sub.name} in section {sec.letter}: {name}")
    return {"ok": True}


# ------------------------------------------------------------------ exams
def _exam_out(e: Exam, classes: list[str], counts: dict | None = None) -> dict:
    return {"id": str(e.id), "name": e.name, "starts_on": e.starts_on.isoformat() if e.starts_on else None, "ends_on": e.ends_on.isoformat() if e.ends_on else None,
            "state": e.state, "state_label": ES.LABELS[e.state], "classes": classes, **(counts or {})}


async def _exam(db: AsyncSession, exam_id: uuid.UUID) -> Exam:
    e = await db.get(Exam, exam_id)
    if e is None:
        raise NotFound("That exam is not there.")
    return e


@router.get("/exams", summary="This session's exams (teachers see the ones open for marks)")
async def exams(db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    if not (_office(user) or Role.TEACHER in user.role_codes):
        raise NotAllowed("Exams are for teachers and the office.")
    cur = await _current(db)
    rows = (await db.execute(select(Exam).where(Exam.session_id == (cur.id if cur else uuid.UUID(int=0))).order_by(Exam.position, Exam.starts_on.nulls_last(), Exam.name))).scalars().all()
    if not _office(user):
        rows = [e for e in rows if e.state != ES.DRAFT]
    out = []
    for e in rows:
        cls = (await db.execute(select(SchoolClass.name).join(Paper, Paper.class_id == SchoolClass.id).where(Paper.exam_id == e.id).group_by(SchoolClass.name, SchoolClass.position)
                                .order_by(SchoolClass.position))).scalars().all()
        papers = (await db.execute(select(func.count()).select_from(Paper).where(Paper.exam_id == e.id))).scalar_one()
        marks = (await db.execute(select(func.count()).select_from(ExamMark).join(Paper, Paper.id == ExamMark.paper_id).where(Paper.exam_id == e.id))).scalar_one()
        out.append(_exam_out(e, list(cls), {"papers": papers, "marks": marks}))
    cl = (await db.execute(select(SchoolClass).order_by(SchoolClass.position))).scalars().all()
    return {"session": cur.name if cur else None, "exams": out, "classes": [{"id": str(c.id), "name": c.name} for c in cl],
            "can_change": Role.ADMIN in user.role_codes, "states": ES.LABELS}


class ExamIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    starts_on: date | None = None
    ends_on: date | None = None
    class_ids: list[uuid.UUID] = Field(default_factory=list, max_length=60)


async def _add_papers(db: AsyncSession, e: Exam, class_ids: list[uuid.UUID]) -> int:
    have = set((await db.execute(select(Paper.subject_id).where(Paper.exam_id == e.id))).scalars())
    n = 0
    for s in (await db.execute(select(Subject).where(Subject.class_id.in_(class_ids or [uuid.UUID(int=0)])))).scalars():
        if s.id not in have:
            db.add(Paper(exam_id=e.id, class_id=s.class_id, subject_id=s.id, total_marks=s.total_marks, pass_marks=s.pass_marks))
            n += 1
    return n


@router.post("/exams", status_code=201, summary="Create an exam for some classes (its papers come from the classes' subjects)")
async def create_exam(body: ExamIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    cur = await _current(db)
    if cur is None:
        raise ValidationFailed("There is no current session.")
    if body.starts_on and body.ends_on and body.ends_on < body.starts_on:
        raise ValidationFailed("The exam ends before it starts.")
    name = sv.clean(body.name)
    if (await db.execute(select(Exam).where(Exam.session_id == cur.id, func.lower(Exam.name) == name.lower()))).scalar_one_or_none():
        raise Conflict(f"There is already an exam called {name} this session.")
    if not body.class_ids:
        raise ValidationFailed("Choose the classes that sit this exam.")
    last = (await db.execute(select(func.max(Exam.position)).where(Exam.session_id == cur.id))).scalar_one()
    e = Exam(session_id=cur.id, name=name, starts_on=body.starts_on, ends_on=body.ends_on, state=ES.DRAFT, position=(last or 0) + 1)
    db.add(e)
    await db.flush()
    n = await _add_papers(db, e, body.class_ids)
    await record(db, "exams.exam", actor=user, entity_type="exam", entity_id=str(e.id), request=request, summary=f"Exam created: {name} ({n} papers)")
    return {"id": str(e.id), "papers": n}


@router.get("/exams/{exam_id}", summary="An exam's papers by class, and how far the marks have come in each section")
async def exam_detail(exam_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require(*OFFICE))) -> dict:
    e = await _exam(db, exam_id)
    papers = (await db.execute(select(Paper, Subject, SchoolClass).join(Subject, Subject.id == Paper.subject_id).join(SchoolClass, SchoolClass.id == Paper.class_id)
                               .where(Paper.exam_id == e.id).order_by(SchoolClass.position, Subject.position))).all()
    secs = (await db.execute(select(Section, SchoolClass, ClassGroup).join(SchoolClass, SchoolClass.id == Section.class_id).outerjoin(ClassGroup, ClassGroup.id == Section.group_id)
                             .where(Section.session_id == e.session_id, Section.class_id.in_({p.class_id for p, _, _ in papers} or {uuid.UUID(int=0)}))
                             .order_by(SchoolClass.position, Section.letter))).all()
    kids = dict((await db.execute(select(Student.section_id, func.count()).where(Student.status == Status.ACTIVE).group_by(Student.section_id))).all())
    entered: dict[tuple, int] = {}
    for pid, sid, n in (await db.execute(select(ExamMark.paper_id, Student.section_id, func.count()).join(Student, Student.id == ExamMark.student_id)
                                         .join(Paper, Paper.id == ExamMark.paper_id).where(Paper.exam_id == e.id).group_by(ExamMark.paper_id, Student.section_id))).all():
        entered[(pid, sid)] = n
    by_class: dict = {}
    for p, sub, c in papers:
        by_class.setdefault(str(c.id), {"class": c.name, "papers": [], "sections": []})["papers"].append(
            {"id": str(p.id), "subject": sub.name, "group_id": str(sub.group_id) if sub.group_id else None, "total": p.total_marks, "pass": p.pass_marks,
             "on": p.on.isoformat() if p.on else None, "counted": p.counted})
    for s, c, g in secs:
        cl = by_class.get(str(c.id))
        if cl is None:
            continue
        mine = [p for p, sub, _ in papers if p.class_id == c.id and (sub.group_id is None or sub.group_id == s.group_id)]
        n = kids.get(s.id, 0)
        done = sum(1 for p in mine if n and entered.get((p.id, s.id), 0) >= n)
        cl["sections"].append({"id": str(s.id), "label": _label(c, g, s), "students": n, "papers": len(mine), "complete": done})
    return {**_exam_out(e, [v["class"] for v in by_class.values()]), "by_class": list(by_class.values()), "can_change": Role.ADMIN in user.role_codes}


class ExamChange(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=60)
    starts_on: date | None = None
    ends_on: date | None = None
    state: str | None = None
    add_class_ids: list[uuid.UUID] = Field(default_factory=list, max_length=60)


@router.put("/exams/{exam_id}", summary="Rename, change the dates, add classes, open for marks, publish the results (or take them back)")
async def change_exam(exam_id: uuid.UUID, body: ExamChange, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    e = await _exam(db, exam_id)
    said = []
    if body.name and sv.clean(body.name) != e.name:
        e.name = sv.clean(body.name)
        said.append("renamed")
    if "starts_on" in body.model_fields_set or "ends_on" in body.model_fields_set:
        e.starts_on, e.ends_on = body.starts_on, body.ends_on
        said.append("dates")
    if body.add_class_ids:
        said.append(f"{await _add_papers(db, e, body.add_class_ids)} papers added")
    told = 0
    if body.state and body.state != e.state:
        if body.state not in ES.ALL:
            raise ValidationFailed("That is not a step of an exam.")
        before, e.state = e.state, body.state
        said.append(ES.LABELS[body.state].lower())
        if body.state == ES.PUBLISHED and before != ES.PUBLISHED:
            told = await _tell_results(db, e, user)
    await record(db, "exams.exam", actor=user, entity_type="exam", entity_id=str(e.id), request=request, summary=f"Exam {e.name}: " + (", ".join(said) or "no change"))
    return {**_exam_out(e, []), "told": told}


async def _tell_results(db: AsyncSession, e: Exam, user: User) -> int:
    from app.messages.models import Kind, Notice, To
    from app.messages.service import send
    class_ids = set((await db.execute(select(Paper.class_id).where(Paper.exam_id == e.id))).scalars())
    for cid in class_ids:
        await send(db, Notice(kind=Kind.NOTICE, title=f"{e.name} results are out", audience=To.CLASS, target_id=cid, to_parents=True, created_by=user.id,
                              body=f"The report card of the {e.name} can be seen and printed from the home page.", link="/home"))
    return len(class_ids)


@router.delete("/exams/{exam_id}", summary="Delete an exam that has no marks yet")
async def delete_exam(exam_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    e = await _exam(db, exam_id)
    if (await db.execute(select(func.count()).select_from(ExamMark).join(Paper, Paper.id == ExamMark.paper_id).where(Paper.exam_id == e.id))).scalar_one():
        raise ValidationFailed("Marks are entered for this exam: it cannot be deleted.")
    await record(db, "exams.exam", actor=user, entity_type="exam", entity_id=str(e.id), request=request, summary=f"Exam deleted: {e.name}")
    await db.delete(e)
    return {"ok": True}


class PaperIn(BaseModel):
    total_marks: int = Field(gt=0, le=1000)
    pass_marks: int = Field(ge=0, le=1000)
    on: date | None = None
    counted: bool = True


@router.put("/exams/papers/{paper_id}", summary="A paper's total and pass marks, its day, and whether it counts in the total")
async def change_paper(paper_id: uuid.UUID, body: PaperIn, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    p = await db.get(Paper, paper_id)
    if p is None:
        raise NotFound("That paper is not there.")
    e = await _exam(db, p.exam_id)
    if e.state == ES.PUBLISHED:
        raise ValidationFailed("The results are out: take them back first to change a paper.")
    if body.pass_marks > body.total_marks:
        raise ValidationFailed("The pass marks are more than the total.")
    top = (await db.execute(select(func.max(ExamMark.marks)).where(ExamMark.paper_id == p.id))).scalar_one()
    if top is not None and top > body.total_marks:
        raise ValidationFailed(f"A student already has {top} marks in this paper: the total cannot be less.")
    p.total_marks, p.pass_marks, p.on, p.counted = body.total_marks, body.pass_marks, body.on, body.counted
    return {"ok": True}


def _num(v: Decimal | None) -> float | None:
    return float(v) if v is not None else None


# ------------------------------------------------------------------ marks entry
async def _can_mark(db: AsyncSession, user: User, sec: Section, sub_id: uuid.UUID) -> bool:
    if _office(user):
        return True
    if sec.class_teacher_id == user.id:
        return True
    t = await db.get(Teaching, (sec.id, sub_id))
    return t is not None and t.teacher_id == user.id


@router.get("/exams/{exam_id}/to-mark", summary="The papers this person enters marks for in an exam, by section")
async def to_mark(exam_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    e = await _exam(db, exam_id)
    rows = (await db.execute(select(Paper, Subject, Section, SchoolClass, ClassGroup).join(Subject, Subject.id == Paper.subject_id)
                             .join(Section, (Section.class_id == Paper.class_id) & (Section.session_id == e.session_id))
                             .join(SchoolClass, SchoolClass.id == Section.class_id).outerjoin(ClassGroup, ClassGroup.id == Section.group_id)
                             .where(Paper.exam_id == e.id, or_(Subject.group_id.is_(None), Subject.group_id == Section.group_id))
                             .order_by(SchoolClass.position, Section.letter, Subject.position))).all()
    kids = dict((await db.execute(select(Student.section_id, func.count()).where(Student.status == Status.ACTIVE).group_by(Student.section_id))).all())
    entered = {(pid, sid): n for pid, sid, n in (await db.execute(select(ExamMark.paper_id, Student.section_id, func.count()).join(Student, Student.id == ExamMark.student_id)
                                                                  .join(Paper, Paper.id == ExamMark.paper_id).where(Paper.exam_id == e.id).group_by(ExamMark.paper_id, Student.section_id))).all()}
    out = []
    for p, sub, s, c, g in rows:
        if not kids.get(s.id) or not await _can_mark(db, user, s, sub.id):
            continue
        out.append({"paper_id": str(p.id), "section_id": str(s.id), "section": _label(c, g, s), "subject": sub.name, "total": p.total_marks,
                    "students": kids.get(s.id, 0), "entered": entered.get((p.id, s.id), 0)})
    return {"exam": _exam_out(e, []), "papers": out, "open": e.state == ES.MARKING or (_office(user) and e.state == ES.DRAFT)}


async def _paper_section(db: AsyncSession, user: User, paper_id: uuid.UUID, section_id: uuid.UUID) -> tuple[Paper, Section, Exam, Subject]:
    p, sec = await db.get(Paper, paper_id), await db.get(Section, section_id)
    if p is None or sec is None or sec.class_id != p.class_id:
        raise NotFound("That paper is not sat by that section.")
    sub = await db.get(Subject, p.subject_id)
    assert sub is not None
    if not await _can_mark(db, user, sec, sub.id):
        raise NotFound("That paper is not sat by that section, or its marks are not yours to enter.")
    return p, sec, await _exam(db, p.exam_id), sub


@router.get("/exams/papers/{paper_id}/sections/{section_id}", summary="A section's students and their marks in one paper")
async def paper_marks(paper_id: uuid.UUID, section_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    p, sec, e, sub = await _paper_section(db, user, paper_id, section_id)
    kids = (await db.execute(select(Student).where(Student.section_id == sec.id, Student.status == Status.ACTIVE).order_by(Student.roll_no, Student.full_name))).scalars().all()
    have = {m.student_id: m for m in (await db.execute(select(ExamMark).where(ExamMark.paper_id == p.id, ExamMark.student_id.in_([k.id for k in kids] or [uuid.UUID(int=0)])))).scalars()}
    c = await db.get(SchoolClass, sec.class_id)
    g = await db.get(ClassGroup, sec.group_id) if sec.group_id else None
    open_ = e.state == ES.MARKING or (_office(user) and e.state == ES.DRAFT)
    return {"exam": e.name, "subject": sub.name, "section": _label(c, g, sec) if c else "", "total": p.total_marks, "pass": p.pass_marks, "open": open_,
            "students": [{"id": str(k.id), "name": k.full_name, "roll_no": k.roll_no, "admission_no": k.admission_no,
                          "marks": _num(have[k.id].marks) if k.id in have else None,
                          "absent": have[k.id].absent if k.id in have else False} for k in kids]}


class MarkIn(BaseModel):
    marks: Decimal | None = Field(default=None, ge=0, le=1000)
    absent: bool = False


class MarksIn(BaseModel):
    marks: dict[uuid.UUID, MarkIn] = Field(max_length=500)


@router.put("/exams/papers/{paper_id}/sections/{section_id}", summary="Save marks (only the students sent change; empty = not entered)")
async def save_marks(paper_id: uuid.UUID, section_id: uuid.UUID, body: MarksIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    p, sec, e, sub = await _paper_section(db, user, paper_id, section_id)
    if not (e.state == ES.MARKING or (_office(user) and e.state == ES.DRAFT)):
        raise ValidationFailed("Marks can be entered once the exam is open for marks (and not after the results are out).")
    kids = set((await db.execute(select(Student.id).where(Student.section_id == sec.id, Student.status == Status.ACTIVE))).scalars())
    saved = 0
    for sid, m in body.marks.items():
        if sid not in kids:
            continue
        if m.marks is not None and m.marks > p.total_marks:
            raise ValidationFailed(f"{sub.name} is out of {p.total_marks}: {m.marks} is too many.")
        row = await db.get(ExamMark, (p.id, sid))
        if m.marks is None and not m.absent:
            if row is not None:
                await db.delete(row)
                saved += 1
            continue
        if row is None:
            db.add(ExamMark(paper_id=p.id, student_id=sid, marks=None if m.absent else m.marks, absent=m.absent, entered_by=user.id))
        else:
            row.marks, row.absent, row.entered_by = (None if m.absent else m.marks), m.absent, user.id
        saved += 1
    if saved:
        await record(db, "exams.marks", actor=user, entity_type="paper", entity_id=str(p.id), request=request,
                     summary=f"{e.name}, {sub.name}, section {sec.letter}: marks of {saved} students")
    return {"saved": saved}


class RemarkIn(BaseModel):
    text: str = Field(default="", max_length=300)


@router.put("/exams/{exam_id}/remarks/{student_id}", summary="The class teacher's remark on a student's report card")
async def save_remark(exam_id: uuid.UUID, student_id: uuid.UUID, body: RemarkIn, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    e = await _exam(db, exam_id)
    s = await db.get(Student, student_id)
    sec = await db.get(Section, s.section_id) if s and s.section_id else None
    if s is None or sec is None or not (sec.class_teacher_id == user.id or _office(user)):
        raise NotFound("That student is not there, or the remark is not yours to write.")
    r = await db.get(Remark, (e.id, s.id))
    if r is None:
        db.add(Remark(exam_id=e.id, student_id=s.id, text=sv.clean(body.text)))
    else:
        r.text = sv.clean(body.text)
    return {"ok": True}


# ------------------------------------------------------------------ results
async def section_results(db: AsyncSession, e: Exam, sec: Section) -> dict:
    """Every student of a section: each paper's marks, the total, %, grade, pass/fail and the position (passed students, by %)."""
    sc = await scale(db)
    subs = {s.id: s for s in await section_subjects(db, sec)}
    papers = [p for p in (await db.execute(select(Paper).where(Paper.exam_id == e.id, Paper.class_id == sec.class_id))).scalars() if p.subject_id in subs]
    papers.sort(key=lambda p: (subs[p.subject_id].position, subs[p.subject_id].name))
    kids = (await db.execute(select(Student).where(Student.section_id == sec.id, Student.status == Status.ACTIVE).order_by(Student.roll_no, Student.full_name))).scalars().all()
    marks = {(m.paper_id, m.student_id): m for m in (await db.execute(select(ExamMark).where(ExamMark.paper_id.in_([p.id for p in papers] or [uuid.UUID(int=0)])))).scalars()}
    remarks = {r.student_id: r.text for r in (await db.execute(select(Remark).where(Remark.exam_id == e.id))).scalars()}
    rows: list[dict[str, Any]] = []
    for k in kids:
        cells, got, out_of, passed, missing = [], Decimal(0), 0, True, 0
        for p in papers:
            m = marks.get((p.id, k.id))
            v = m.marks if m and m.marks is not None else None
            ab = bool(m and m.absent)
            ok = v is not None and v >= p.pass_marks
            if m is None:
                missing += 1
            if p.counted:
                out_of += p.total_marks
                got += v or 0
                if not ok:
                    passed = False
            pct = float(v) * 100 / p.total_marks if v is not None else None
            cells.append({"paper_id": str(p.id), "subject": subs[p.subject_id].name, "total": p.total_marks, "pass": p.pass_marks, "counted": p.counted,
                          "marks": float(v) if v is not None else None, "absent": ab, "passed": ok, "grade": grade_of(pct, sc) if v is not None else ("Abs" if ab else "-")})
        pct = round(float(got) * 100 / out_of, 2) if out_of else None
        rows.append({"id": str(k.id), "name": k.full_name, "roll_no": k.roll_no, "admission_no": k.admission_no, "cells": cells, "obtained": float(got),
                     "total": out_of, "percent": pct, "grade": grade_of(pct, sc), "passed": passed and not missing, "missing": missing, "remark": remarks.get(k.id, "")})
    ranked = sorted((r for r in rows if r["passed"]), key=lambda r: -(r["percent"] or 0))
    pos, last, n = 0, None, 0
    for r in ranked:
        n += 1
        if r["percent"] != last:
            pos, last = n, r["percent"]
        r["position"] = pos
    for r in rows:
        r.setdefault("position", None)
        r["result"] = "Pass" if r["passed"] else ("Incomplete" if r["missing"] and all(c["passed"] or c["marks"] is None and not c["absent"] for c in r["cells"]) else "Fail")
    return {"subjects": [{"paper_id": str(p.id), "name": subs[p.subject_id].name, "total": p.total_marks, "pass": p.pass_marks} for p in papers], "rows": rows,
            "scale": sc, "passed": sum(1 for r in rows if r["passed"]), "students": len(rows)}


async def _results_allowed(db: AsyncSession, user: User, sec: Section) -> bool:
    if _office(user):
        return True
    if sec.class_teacher_id == user.id:
        return True
    return (await db.execute(select(Teaching).where(Teaching.section_id == sec.id, Teaching.teacher_id == user.id))).first() is not None


@router.get("/exams/{exam_id}/results", summary="A section's results in an exam (office, its class teacher, its subject teachers)")
async def results(exam_id: uuid.UUID, section_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    e = await _exam(db, exam_id)
    sec = await db.get(Section, section_id)
    if sec is None or not await _results_allowed(db, user, sec):
        raise NotFound("That section is not there.")
    c = await db.get(SchoolClass, sec.class_id)
    g = await db.get(ClassGroup, sec.group_id) if sec.group_id else None
    return {"exam": _exam_out(e, []), "section": _label(c, g, sec) if c else "", "is_class_teacher": sec.class_teacher_id == user.id or _office(user),
            **await section_results(db, e, sec)}


async def report(db: AsyncSession, e: Exam, s: Student) -> dict:
    sec = await db.get(Section, s.section_id) if s.section_id else None
    if sec is None:
        raise NotFound("The student is not in a section.")
    res = await section_results(db, e, sec)
    me = next((r for r in res["rows"] if r["id"] == str(s.id)), None)
    if me is None:
        raise NotFound("No result for this student.")
    c = await db.get(SchoolClass, sec.class_id)
    g = await db.get(ClassGroup, sec.group_id) if sec.group_id else None
    school = await db.get(School, 1)
    fam = await db.get(Family, s.family_id)
    sess = await db.get(Session, e.session_id)
    teacher = await db.get(User, sec.class_teacher_id) if sec.class_teacher_id else None
    from app.attendance.router import student_summary
    att = await student_summary(db, s)
    return {"exam": _exam_out(e, []), "session": sess.name if sess else "", "school": {"name": school.name if school else "", "address": school.address if school else "",
            "phone": school.phone if school else "", "has_logo": bool(school and school.logo)},
            "student": {"id": str(s.id), "name": s.full_name, "admission_no": s.admission_no, "roll_no": s.roll_no, "father": fam.father_name if fam else "",
                        "class": _label(c, g, sec) if c else "", "has_photo": bool(s.photo)},
            "result": me, "of": res["students"], "class_teacher": teacher.full_name if teacher else "", "attendance": att["session"], "scale": res["scale"]}


@router.get("/exams/{exam_id}/report/{student_id}", summary="One student's report card (parents and students once the results are out)")
async def report_card(exam_id: uuid.UUID, student_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    e = await _exam(db, exam_id)
    s = await db.get(Student, student_id)
    if s is None:
        raise NotFound("That student is not there.")
    sec = await db.get(Section, s.section_id) if s.section_id else None
    staff_ok = sec is not None and await _results_allowed(db, user, sec)
    if not staff_ok:
        fam = await db.get(Family, s.family_id)
        mine = (fam is not None and fam.parent_user_id == user.id) or s.user_id == user.id
        if not mine or e.state != ES.PUBLISHED:
            raise NotFound("That report card is not there (yet).")
    return await report(db, e, s)


@router.get("/exams-mine", summary="A parent's or student's published results, for each child")
async def mine(db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    from app.messages.service import my_children
    kids = await my_children(db, user)
    out = []
    for k in kids:
        sec = await db.get(Section, k.section_id) if k.section_id else None
        if sec is None:
            continue
        exs = (await db.execute(select(Exam).join(Paper, Paper.exam_id == Exam.id).where(Exam.state == ES.PUBLISHED, Exam.session_id == sec.session_id,
                                                                                         Paper.class_id == sec.class_id).group_by(Exam.id).order_by(Exam.position.desc()))).scalars().all()
        res = []
        for e in exs:
            r = next((x for x in (await section_results(db, e, sec))["rows"] if x["id"] == str(k.id)), None)
            if r:
                res.append({"exam_id": str(e.id), "exam": e.name, "percent": r["percent"], "grade": r["grade"], "position": r["position"], "result": r["result"]})
        out.append({"student_id": str(k.id), "name": k.full_name, "results": res})
    return {"children": out}


# ------------------------------------------------------------------ the grade scale
@router.get("/exam-scale", summary="The grade scale")
async def get_scale(db: AsyncSession = Depends(get_db), user: User = Depends(require(*OFFICE))) -> dict:
    return {"scale": await scale(db), "default": DEFAULT_SCALE, "can_change": Role.ADMIN in user.role_codes}


class ScaleRow(BaseModel):
    min: int = Field(ge=0, le=100)
    grade: str = Field(min_length=1, max_length=4)
    remark: str = Field(default="", max_length=40)


class ScaleIn(BaseModel):
    scale: list[ScaleRow] = Field(min_length=2, max_length=12)


@router.put("/exam-scale", summary="Change the grade scale (the lowest grade must start at 0%)")
async def set_scale(body: ScaleIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    rows = sorted((r.model_dump() for r in body.scale), key=lambda r: -r["min"])
    if rows[-1]["min"] != 0:
        raise ValidationFailed("The lowest grade must start at 0%.")
    if len({r["min"] for r in rows}) != len(rows) or len({r["grade"] for r in rows}) != len(rows):
        raise ValidationFailed("Each grade needs its own name and its own starting %.")
    s = await db.get(ExamSettings, 1)
    if s is None:
        db.add(ExamSettings(id=1, scale=rows))
    else:
        s.scale = rows
    await record(db, "exams.scale", actor=user, entity_type="exam_settings", entity_id="1", request=request,
                 summary="Grade scale: " + ", ".join(f"{r['grade']} {r['min']}%" for r in rows))
    return {"scale": rows}


async def child_results(db: AsyncSession, s: Student) -> list[dict]:
    """The published results of one child this session (for the parent's home card), newest first."""
    sec = await db.get(Section, s.section_id) if s.section_id else None
    if sec is None:
        return []
    exs = (await db.execute(select(Exam).join(Paper, Paper.exam_id == Exam.id).where(Exam.state == ES.PUBLISHED, Exam.session_id == sec.session_id,
                                                                                     Paper.class_id == sec.class_id).group_by(Exam.id).order_by(Exam.position.desc()).limit(3))).scalars().all()
    out = []
    for e in exs:
        r = next((x for x in (await section_results(db, e, sec))["rows"] if x["id"] == str(s.id)), None)
        if r:
            out.append({"exam_id": str(e.id), "exam": e.name, "percent": r["percent"], "grade": r["grade"], "position": r["position"], "result": r["result"]})
    return out


@router.get("/students/{student_id}/results", summary="One student's published results this session (the student record's Academics tab)")
async def student_results(student_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require(Role.ADMIN, Role.PRINCIPAL, Role.ACCOUNTS))) -> dict:
    s = await db.get(Student, student_id)
    if s is None:
        raise NotFound("No such student.")
    return {"items": await child_results(db, s)}
