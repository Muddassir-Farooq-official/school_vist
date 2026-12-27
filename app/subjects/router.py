"""The Subjects page (as vist_lms's Courses page): the Catalog (each subject once, with a code), the Curriculum (the
subjects of each class, with their marks), Offerings (subject teachers: app/exams/router.py /teaching) and Teacher
performance. School admins change the catalog and curriculum; the principal sees everything."""
from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth.models import Role, User
from app.core.db import get_db
from app.core.deps import require
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.exams.models import Exam, ExamMark, ExamState, Paper, Teaching
from app.school.models import ClassGroup, SchoolClass, Section, Session, Subject, SubjectCatalog
from app.students.models import Status, Student
from app.students.router import today as school_today
from app.students.service import clean
from app.timetable.models import DiaryEntry, Slot

router = APIRouter(prefix="/api/v1/subjects", tags=["subjects"])
SEE = (Role.ADMIN, Role.PRINCIPAL)
admin = require(Role.ADMIN)


# ------------------------------------------------------------------ catalog
@router.get("/catalog", summary="Every subject of the school, once, with its code and the classes it is taught in")
async def catalog(db: AsyncSession = Depends(get_db), user: User = Depends(require(*SEE))) -> dict:
    items = (await db.execute(select(SubjectCatalog).order_by(SubjectCatalog.position, SubjectCatalog.name))).scalars().all()
    used: dict = {}
    for cid, cname in (await db.execute(select(Subject.catalog_id, SchoolClass.name).join(SchoolClass, SchoolClass.id == Subject.class_id)
                                        .order_by(SchoolClass.position))).all():
        names = used.setdefault(cid, [])
        if cname not in names:
            names.append(cname)
    return {"can_change": Role.ADMIN in user.role_codes,
            "items": [{"id": str(c.id), "code": c.code, "name": c.name, "is_active": c.is_active, "classes": used.get(c.id, [])} for c in items]}


class CatalogIn(BaseModel):
    code: str = Field(default="", max_length=12)
    name: str = Field(min_length=1, max_length=60)
    is_active: bool = True


def _code(raw: str) -> str:
    code = clean(raw).upper().replace(" ", "")
    if code and not code.replace("-", "").isalnum():
        raise ValidationFailed("The code is letters and numbers, like ENG or MATH9.", details={"field": "code"})
    return code


@router.post("/catalog", status_code=201, summary="Add a subject to the catalog (school admins)")
async def catalog_add(body: CatalogIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    from app.subjects.codes import make_code

    name, code = clean(body.name), _code(body.code)
    if (await db.execute(select(SubjectCatalog.id).where(func.lower(SubjectCatalog.name) == name.lower()))).first():
        raise Conflict(f"{name} is already in the catalog.", details={"field": "name"})
    taken = set((await db.execute(select(SubjectCatalog.code))).scalars())
    code = code or make_code(name, taken)
    if code in taken:
        raise Conflict(f"The code {code} is already used.", details={"field": "code"})
    n = (await db.execute(select(func.count()).select_from(SubjectCatalog))).scalar_one()
    c = SubjectCatalog(code=code, name=name, is_active=body.is_active, position=n)
    db.add(c)
    await db.flush()
    await record(db, "subjects.catalog", actor=user, entity_type="subject", entity_id=str(c.id), request=request, summary=f"Subject added to the catalog: {code} {name}")
    return {"id": str(c.id), "code": code}


@router.patch("/catalog/{cid}", summary="Change a catalog subject (its name changes in every class)")
async def catalog_change(cid: uuid.UUID, body: CatalogIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    c = await db.get(SubjectCatalog, cid)
    if c is None:
        raise NotFound("No such subject.")
    name, code = clean(body.name), _code(body.code) or c.code
    if (await db.execute(select(SubjectCatalog.id).where(func.lower(SubjectCatalog.name) == name.lower(), SubjectCatalog.id != cid))).first():
        raise Conflict(f"{name} is already in the catalog.", details={"field": "name"})
    if (await db.execute(select(SubjectCatalog.id).where(SubjectCatalog.code == code, SubjectCatalog.id != cid))).first():
        raise Conflict(f"The code {code} is already used.", details={"field": "code"})
    before = f"{c.code} {c.name}"
    c.code, c.name, c.is_active = code, name, body.is_active
    for s in (await db.execute(select(Subject).where(Subject.catalog_id == cid))).scalars():
        s.name = name
    await record(db, "subjects.catalog", actor=user, entity_type="subject", entity_id=str(c.id), request=request,
                 summary=f"Catalog subject changed: {before} → {code} {name}" + ("" if body.is_active else " (not offered)"))
    return {"ok": True}


@router.delete("/catalog/{cid}", summary="Remove a catalog subject no class teaches")
async def catalog_remove(cid: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    c = await db.get(SubjectCatalog, cid)
    if c is None:
        raise NotFound("No such subject.")
    if (await db.execute(select(Subject.id).where(Subject.catalog_id == cid))).first():
        raise ValidationFailed(f"{c.name} is taught in a class. Take it out of the curriculum first, or mark it not offered.")
    await db.delete(c)
    await record(db, "subjects.catalog", actor=user, entity_type="subject", entity_id=str(cid), request=request, summary=f"Catalog subject removed: {c.code} {c.name}")
    return {"ok": True}


# ------------------------------------------------------------------ curriculum
@router.get("/curriculum", summary="The subjects of each class (or one class), with their marks")
async def curriculum(class_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(require(*SEE))) -> dict:
    classes = (await db.execute(select(SchoolClass).order_by(SchoolClass.position))).scalars().all()
    counts = dict((await db.execute(select(Subject.class_id, func.count()).group_by(Subject.class_id))).all())
    out: dict = {"can_change": Role.ADMIN in user.role_codes,
                 "classes": [{"id": str(c.id), "name": c.name, "subjects": counts.get(c.id, 0)} for c in classes]}
    if class_id:
        c = await db.get(SchoolClass, class_id)
        if c is None:
            raise NotFound("No such class.")
        groups = (await db.execute(select(ClassGroup).where(ClassGroup.class_id == c.id).order_by(ClassGroup.position))).scalars().all()
        rows = (await db.execute(select(Subject, SubjectCatalog).join(SubjectCatalog, SubjectCatalog.id == Subject.catalog_id)
                                 .where(Subject.class_id == c.id).order_by(Subject.position, Subject.name))).all()
        cat = (await db.execute(select(SubjectCatalog).where(SubjectCatalog.is_active).order_by(SubjectCatalog.position, SubjectCatalog.name))).scalars().all()
        gname = {g.id: g.name for g in groups}
        out.update({"class": {"id": str(c.id), "name": c.name}, "groups": [{"id": str(g.id), "name": g.name} for g in groups],
                    "subjects": [{"id": str(s.id), "catalog_id": str(k.id), "code": k.code, "name": s.name, "group_id": str(s.group_id) if s.group_id else None,
                                  "group": gname.get(s.group_id, "") if s.group_id else "", "total_marks": s.total_marks, "pass_marks": s.pass_marks,
                                  "practical_marks": s.practical_marks} for s, k in rows],
                    "catalog": [{"id": str(k.id), "code": k.code, "name": k.name} for k in cat]})
    return out


class PlaceIn(BaseModel):
    class_id: uuid.UUID
    group_id: uuid.UUID | None = None
    catalog_id: uuid.UUID
    total_marks: int = Field(default=100, ge=1, le=1000)
    pass_marks: int = Field(default=33, ge=0, le=1000)
    practical_marks: int = Field(default=0, ge=0, le=1000)


@router.post("/curriculum", status_code=201, summary="Put a catalog subject into a class (or one group of it)")
async def place(body: PlaceIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    c = await db.get(SchoolClass, body.class_id)
    k = await db.get(SubjectCatalog, body.catalog_id)
    if c is None or k is None:
        raise NotFound("No such class or subject.")
    if body.group_id:
        g = await db.get(ClassGroup, body.group_id)
        if g is None or g.class_id != c.id:
            raise ValidationFailed("That group is not part of this class.")
    if body.pass_marks > body.total_marks or body.practical_marks >= body.total_marks:
        raise ValidationFailed("The pass marks are at most the total, and the practical part is less than the total.")
    if (await db.execute(select(Subject.id).where(Subject.class_id == c.id, Subject.catalog_id == k.id,
                                                  (Subject.group_id == body.group_id) if body.group_id else Subject.group_id.is_(None)))).first():
        raise Conflict(f"{c.name} already has {k.name}" + (" for this group." if body.group_id else "."))
    n = (await db.execute(select(func.count()).select_from(Subject).where(Subject.class_id == c.id))).scalar_one()
    s = Subject(class_id=c.id, group_id=body.group_id, catalog_id=k.id, name=k.name, total_marks=body.total_marks, pass_marks=body.pass_marks,
                practical_marks=body.practical_marks, position=n)
    db.add(s)
    await db.flush()
    await record(db, "setup.subject", actor=user, entity_type="class", entity_id=str(c.id), request=request,
                 summary=f"Subject added to {c.name}: {k.code} {k.name} ({body.total_marks}, pass {body.pass_marks})")
    return {"id": str(s.id)}


# ------------------------------------------------------------------ teacher performance
@router.get("/performance", summary="Each subject teacher: what they teach, periods a week, diary kept, and their subjects' results")
async def performance(exam_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(require(*SEE))) -> dict:
    cur = (await db.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    exams: list[Exam] = []
    if cur is not None:
        q = select(Exam).where(Exam.session_id == cur.id).where(Exam.state == ExamState.PUBLISHED).order_by(Exam.position, Exam.name)
        exams = list((await db.execute(q)).scalars())
    exam = next((e for e in exams if e.id == exam_id), exams[0] if exams else None)
    teach = (await db.execute(select(Teaching, Section).join(Section, Section.id == Teaching.section_id)
                              .where(Section.session_id == (cur.id if cur else uuid.UUID(int=0))))).all()
    people: dict = {}
    for t, sec in teach:
        p = people.setdefault(t.teacher_id, {"pairs": set(), "sections": set(), "subjects": set()})
        p["pairs"].add((sec.id, t.subject_id))
        p["sections"].add(sec.id)
        p["subjects"].add(t.subject_id)
    names = {u.id: u.full_name for u in (await db.execute(select(User).where(User.id.in_(list(people) or [uuid.UUID(int=0)])))).scalars()}
    slots = dict((await db.execute(select(Slot.teacher_id, func.count()).where(Slot.teacher_id.in_(list(people) or [uuid.UUID(int=0)]))
                                   .group_by(Slot.teacher_id))).all())
    since = school_today() - timedelta(days=30)
    diary = dict((await db.execute(select(DiaryEntry.written_by, func.count()).where(DiaryEntry.on >= since, DiaryEntry.written_by.in_(list(people) or [uuid.UUID(int=0)]))
                                   .group_by(DiaryEntry.written_by))).all())
    marks: dict = {}
    if exam is not None:
        rows = (await db.execute(select(ExamMark, Paper, Student).join(Paper, Paper.id == ExamMark.paper_id).join(Student, Student.id == ExamMark.student_id)
                                 .where(Paper.exam_id == exam.id, ExamMark.absent.is_(False), ExamMark.marks.is_not(None), Student.status == Status.ACTIVE))).all()
        for m, paper, st in rows:
            for tid, p in people.items():
                if (st.section_id, paper.subject_id) in p["pairs"]:
                    agg = marks.setdefault(tid, {"sum": 0.0, "n": 0, "passed": 0})
                    got = float(m.marks or 0)
                    agg["sum"] += 100 * got / paper.total_marks if paper.total_marks else 0
                    agg["n"] += 1
                    agg["passed"] += got >= paper.pass_marks
    out = []
    for tid, p in people.items():
        mk = marks.get(tid)
        out.append({"id": str(tid), "name": names.get(tid, ""), "subjects": len(p["subjects"]), "sections": len(p["sections"]), "classes": len(p["pairs"]),
                    "periods": slots.get(tid, 0), "diary_30_days": diary.get(tid, 0),
                    "average": round(mk["sum"] / mk["n"], 1) if mk and mk["n"] else None, "pass_rate": round(100 * mk["passed"] / mk["n"]) if mk and mk["n"] else None,
                    "marks": mk["n"] if mk else 0})
    out.sort(key=lambda x: (-float(x["average"] if x["average"] is not None else -1), str(x["name"])))
    return {"exam": {"id": str(exam.id), "name": exam.name} if exam else None, "exams": [{"id": str(e.id), "name": e.name} for e in exams], "items": out}
