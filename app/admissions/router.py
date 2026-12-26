"""Admissions (Phase 1b): applicants from the first inquiry to admission, test and interview marks, the Class 11 merit
list, and each class's admission settings. See app/admissions/models.py for the owner's decisions."""
from __future__ import annotations

import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.admissions.models import MERIT_WEIGHTS, PASS_PERCENT, AdmissionClass, Applicant, Examiner, Seats, Step
from app.audit.service import record
from app.auth.models import Role, User, UserRole
from app.core.db import get_db
from app.core.deps import require
from app.core.errors import Conflict, NotAllowed, NotFound, ValidationFailed
from app.school.models import Campus, ClassGroup, School, SchoolClass, Session
from app.students import router as st
from app.students import service as sv
from app.students.models import BLOOD_GROUPS, RELATIONS, Family, Student

router = APIRouter(prefix="/api/v1/admissions", tags=["admissions"])
staff = require(*sv.STAFF)
admin = require(Role.ADMIN)
markers = require(Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.TEACHER)
MERIT_STAGE = "HSSC1"                      # Class 11 (First Year)

STUDENT_FIELDS = ("full_name", "gender", "b_form", "religion", "nationality", "blood_group", "medical_notes", "previous_school", "previous_class",
                  "previous_result", "photo")
FAMILY_FIELDS = ("guardian_cnic", "father_name", "guardian_relation", "guardian_name", "mother_name", "mother_cnic", "mobile", "mobile2", "address")


# ------------------------------------------------------------------ the sessions admissions are open for: current and next
async def _open_sessions(db: AsyncSession) -> list[Session]:
    cur = (await db.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    nxt = await st.next_session(db)
    return [s for s in (cur, nxt) if s is not None]


async def _setting(db: AsyncSession, session_id: uuid.UUID, class_id: uuid.UUID) -> AdmissionClass | None:
    return (await db.execute(select(AdmissionClass).where(AdmissionClass.session_id == session_id, AdmissionClass.class_id == class_id))).scalar_one_or_none()


def _pct(got, total) -> float | None:
    if got is None or not total:
        return None
    return float(got) * 100.0 / float(total)


# ------------------------------------------------------------------ settings (school admins)
@router.get("/settings", summary="Each class's admission test and interview, its examiners, and the Class 11 seats, for one session")
async def get_settings(session_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    sessions = await _open_sessions(db)
    if not sessions:
        return {"sessions": [], "classes": [], "teachers": [], "seats": []}
    sess = next((s for s in sessions if s.id == session_id), sessions[0])
    classes = (await db.execute(select(SchoolClass).order_by(SchoolClass.position, SchoolClass.name))).scalars().all()
    settings_ = {a.class_id: a for a in (await db.execute(select(AdmissionClass).where(AdmissionClass.session_id == sess.id))).scalars()}
    ex = (await db.execute(select(Examiner.admission_class_id, Examiner.user_id))).all()
    teachers = (await db.execute(select(User).join(UserRole, UserRole.user_id == User.id).where(UserRole.role == Role.TEACHER, User.is_active)
                                 .distinct().order_by(User.full_name))).scalars().all()
    campuses = (await db.execute(select(Campus).order_by(Campus.position, Campus.name))).scalars().all()
    groups = (await db.execute(select(ClassGroup).order_by(ClassGroup.position))).scalars().all()
    seats = {(x.campus_id, x.group_id): x.seats for x in (await db.execute(select(Seats).where(Seats.session_id == sess.id))).scalars()}
    out_classes = []
    for c in classes:
        a = settings_.get(c.id)
        out_classes.append({"id": str(c.id), "name": c.name, "merit": c.stage == MERIT_STAGE,
                            "test_total": a.test_total if a else None, "interview_total": a.interview_total if a else None,
                            "test_when": a.test_when if a else "", "test_place": a.test_place if a else "",
                            "examiner_ids": [str(u) for aid, u in ex if a and aid == a.id]})
    merit_classes = {c.id for c in classes if c.stage == MERIT_STAGE}
    return {"sessions": [{"id": str(s.id), "name": s.name, "current": s.is_current} for s in sessions], "session_id": str(sess.id),
            "classes": out_classes, "teachers": [{"id": str(t.id), "name": t.full_name, "username": t.username} for t in teachers],
            "seats": [{"campus_id": str(cp.id), "campus": cp.name, "group_id": str(g.id), "group": g.name, "seats": seats.get((cp.id, g.id), 0)}
                      for cp in campuses for g in groups if g.class_id in merit_classes]}


class ClassSettingIn(BaseModel):
    session_id: uuid.UUID
    class_id: uuid.UUID
    test_total: int | None = Field(default=None, ge=1, le=1000)
    interview_total: int | None = Field(default=None, ge=1, le=1000)
    test_when: str = Field(default="", max_length=80)
    test_place: str = Field(default="", max_length=120)
    examiner_ids: list[uuid.UUID] = Field(default_factory=list, max_length=40)


@router.put("/settings/classes", summary="A class's admission test and interview (out of how many marks), the test's time and place, its examiners")
async def set_class(body: ClassSettingIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    if body.session_id not in {s.id for s in await _open_sessions(db)}:
        raise ValidationFailed("Admissions are set up for the current session or the next one.")
    cls = await db.get(SchoolClass, body.class_id)
    if cls is None:
        raise NotFound("That class is not there.")
    if cls.stage == MERIT_STAGE and not (body.test_total and body.interview_total):
        raise ValidationFailed(f"{cls.name} has a merit list (Matric 50%, test 30%, interview 20%): give the test and interview totals.")
    a = await _setting(db, body.session_id, body.class_id)
    if a is None:
        a = AdmissionClass(session_id=body.session_id, class_id=body.class_id)
        db.add(a)
    a.test_total, a.interview_total = body.test_total, body.interview_total
    a.test_when, a.test_place = sv.clean(body.test_when), sv.clean(body.test_place)
    await db.flush()
    teachers = set((await db.execute(select(UserRole.user_id).where(UserRole.role == Role.TEACHER, UserRole.user_id.in_(body.examiner_ids or [uuid.UUID(int=0)])))).scalars())
    if set(body.examiner_ids) - teachers:
        raise ValidationFailed("Examiners must be teachers.")
    await db.execute(delete(Examiner).where(Examiner.admission_class_id == a.id))
    db.add_all([Examiner(admission_class_id=a.id, user_id=u) for u in teachers])
    sess = await db.get(Session, body.session_id)
    await record(db, "admissions.settings", actor=user, entity_type="admission_class", entity_id=str(a.id),
                 summary=f"Admissions to {cls.name} ({sess.name if sess else ''}): " + (f"test out of {a.test_total}" if a.test_total else "no test") + ", "
                 + (f"interview out of {a.interview_total}" if a.interview_total else "no interview") + f", {len(teachers)} examiner(s)", request=request)
    return {"ok": True}


class SeatsIn(BaseModel):
    session_id: uuid.UUID
    campus_id: uuid.UUID
    group_id: uuid.UUID
    seats: int = Field(ge=0, le=5000)


@router.put("/settings/seats", summary="Class 11 seats for one group at one campus")
async def set_seats(body: SeatsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    g = await db.get(ClassGroup, body.group_id)
    cls = await db.get(SchoolClass, g.class_id) if g else None
    cp = await db.get(Campus, body.campus_id)
    if g is None or cls is None or cls.stage != MERIT_STAGE or cp is None:
        raise ValidationFailed("Seats are set for a Class 11 group at a campus.")
    row = (await db.execute(select(Seats).where(Seats.session_id == body.session_id, Seats.campus_id == body.campus_id, Seats.group_id == body.group_id))).scalar_one_or_none()
    if row is None:
        row = Seats(session_id=body.session_id, campus_id=body.campus_id, group_id=body.group_id)
        db.add(row)
    row.seats = body.seats
    await record(db, "admissions.seats", actor=user, entity_type="admission_seats", entity_id=f"{body.campus_id}:{body.group_id}",
                 summary=f"Seats for {cls.name} {g.name} at {cp.name}: {body.seats}", request=request)
    return {"ok": True}


# ------------------------------------------------------------------ what the forms need
@router.get("/options", summary="Sessions, classes with groups, campuses and the choices the applicant form needs")
async def options(db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    sessions = await _open_sessions(db)
    classes = (await db.execute(select(SchoolClass).order_by(SchoolClass.position, SchoolClass.name))).scalars().all()
    groups = (await db.execute(select(ClassGroup).order_by(ClassGroup.position))).scalars().all()
    scope = sv.campus_scope(user)
    campuses = [c for c in (await db.execute(select(Campus).where(Campus.is_active).order_by(Campus.position, Campus.name))).scalars()
                if scope is None or c.id in scope]
    sett = {(a.session_id, a.class_id): a for a in (await db.execute(select(AdmissionClass))).scalars()}
    sections = []
    for s in sessions:
        sections += [{**p, "session_id": str(s.id)} for p in await st._places(db, user, s.id)]
    return {"sessions": [{"id": str(s.id), "name": s.name, "current": s.is_current} for s in sessions],
            "classes": [{"id": str(c.id), "name": c.name, "merit": c.stage == MERIT_STAGE,
                         "groups": [{"id": str(g.id), "name": g.name} for g in groups if g.class_id == c.id]} for c in classes],
            "campuses": [{"id": str(c.id), "name": c.name} for c in campuses],
            "settings": [{"session_id": str(k[0]), "class_id": str(k[1]), "test_total": a.test_total, "interview_total": a.interview_total}
                         for k, a in sett.items()],
            "sections": sections, "first_class_id": str(await st._first_class_id(db) or "") or None,
            "steps": Step.LABELS, "blood_groups": BLOOD_GROUPS, "relations": RELATIONS, "pass_percent": PASS_PERCENT, "today": st.today().isoformat(),
            "makes_challans": bool({Role.ADMIN, Role.ACCOUNTS} & set(user.role_codes)),
            "admin": Role.ADMIN in user.role_codes}


# ------------------------------------------------------------------ applicants
class ApplicantIn(BaseModel):
    session_id: uuid.UUID
    class_id: uuid.UUID
    group_id: uuid.UUID | None = None
    campus_id: uuid.UUID
    existing_admission_no: str = Field(default="", max_length=20)     # one of the school's own students (e.g. Class 10 -> Class 11)
    how_heard: str = Field(default="", max_length=80)
    notes: str = Field(default="", max_length=500)
    full_name: str = Field(min_length=3, max_length=120)
    gender: str = Field(default="", pattern="^(|M|F)$")
    date_of_birth: str = Field(default="", max_length=10)
    b_form: str = Field(default="", max_length=20)
    religion: str = Field(default="Islam", max_length=30)
    nationality: str = Field(default="Pakistani", max_length=40)
    blood_group: str = Field(default="", max_length=3)
    medical_notes: str = Field(default="", max_length=500)
    previous_school: str = Field(default="", max_length=150)
    previous_class: str = Field(default="", max_length=40)
    previous_result: str = Field(default="", max_length=150)
    photo: str = Field(default="", max_length=80)
    guardian_cnic: str = Field(default="", max_length=20)
    father_name: str = Field(default="", max_length=120)
    guardian_relation: str = Field(default="Father", max_length=20)
    guardian_name: str = Field(default="", max_length=120)
    mother_name: str = Field(default="", max_length=120)
    mother_cnic: str = Field(default="", max_length=20)
    mobile: str = Field(max_length=20)
    mobile2: str = Field(default="", max_length=20)
    address: str = Field(default="", max_length=250)
    matric_obtained: int | None = Field(default=None, ge=0, le=2000)
    matric_total: int | None = Field(default=None, ge=1, le=2000)


async def _place(db: AsyncSession, user: User, body: ApplicantIn) -> tuple[Session, SchoolClass, ClassGroup | None, Campus]:
    sess = await db.get(Session, body.session_id)
    if sess is None or sess.id not in {s.id for s in await _open_sessions(db)}:
        raise ValidationFailed("Applications are for the current session or the next one.")
    cls = await db.get(SchoolClass, body.class_id)
    if cls is None:
        raise NotFound("That class is not there.")
    g = await db.get(ClassGroup, body.group_id) if body.group_id else None
    if body.group_id and (g is None or g.class_id != cls.id):
        raise ValidationFailed("That group is not one of this class's groups.")
    has_groups = (await db.execute(select(ClassGroup.id).where(ClassGroup.class_id == cls.id).limit(1))).first() is not None
    if has_groups and g is None and cls.stage == MERIT_STAGE:
        raise ValidationFailed(f"Choose the group the applicant wants in {cls.name}.")
    cp = await db.get(Campus, body.campus_id)
    if cp is None:
        raise NotFound("That campus is not there.")
    if not sv.in_scope(user, cp.id):
        raise NotAllowed("That campus is not one you look after.")
    return sess, cls, g, cp


def _fields(body: ApplicantIn) -> dict:
    """Light checks while the form is filled bit by bit: what is given must look right; nothing is required yet."""
    from datetime import date as _date

    v: dict = {k: sv.clean(getattr(body, k)) for k in STUDENT_FIELDS + FAMILY_FIELDS}
    v["guardian_cnic"] = sv.id_number(v["guardian_cnic"], "father's / guardian's CNIC", required=False)
    v["mother_cnic"] = sv.id_number(v["mother_cnic"], "mother's CNIC", required=False)
    v["b_form"] = sv.id_number(v["b_form"], "B-Form number", required=False)
    v["mobile"] = sv.mobile_number(body.mobile)
    v["mobile2"] = sv.mobile_number(body.mobile2, "second contact number", required=False)
    if v["photo"] and sv.photo_path(v["photo"]) is None:
        raise ValidationFailed("That photo is not there any more: choose it again.")
    try:
        v["date_of_birth"] = _date.fromisoformat(body.date_of_birth) if body.date_of_birth else None
    except ValueError:
        raise ValidationFailed("The date of birth does not look right.") from None
    if body.matric_obtained is not None and body.matric_total is not None and body.matric_obtained > body.matric_total:
        raise ValidationFailed("Matric marks obtained cannot be more than the total.")
    v.update(gender=body.gender, matric_obtained=body.matric_obtained, matric_total=body.matric_total,
             how_heard=sv.clean(body.how_heard), notes=sv.clean(body.notes))
    return v


async def _existing(db: AsyncSession, user: User, adm_no: str) -> Student | None:
    if not adm_no.strip():
        return None
    s = (await db.execute(select(Student).where(Student.admission_no == sv.clean(adm_no).upper()))).scalar_one_or_none()
    if s is None or not sv.in_scope(user, s.campus_id):
        raise ValidationFailed(f"There is no student {adm_no} here.")
    return s


async def _copy_from(db: AsyncSession, a: Applicant, s: Student) -> None:
    """One of the school's own students applying (e.g. Class 10 -> 11): their record fills what the form leaves empty."""
    f = await db.get(Family, s.family_id)
    school = await db.get(School, 1)
    for k in STUDENT_FIELDS:
        if not getattr(a, k):
            setattr(a, k, getattr(s, k))
    if a.date_of_birth is None:
        a.date_of_birth = s.date_of_birth
    if not a.previous_school and school:
        a.previous_school = school.name
    for k in FAMILY_FIELDS:
        if f is not None and not getattr(a, k):
            setattr(a, k, getattr(f, k))


@router.post("/applicants", status_code=201, summary="A new inquiry: an application number; the rest of the form can follow bit by bit")
async def add_applicant(body: ApplicantIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    sess, cls, g, cp = await _place(db, user, body)
    v = _fields(body)
    year = sess.starts_on.year
    n: int = (await db.execute(text("INSERT INTO application_counters (year, last) VALUES (:y, 1) ON CONFLICT (year) DO UPDATE "
                               "SET last = application_counters.last + 1 RETURNING last"), {"y": year})).scalar_one()
    a = Applicant(application_no=f"APP-{year}-{n:04d}", session_id=sess.id, class_id=cls.id, group_id=g.id if g else None, campus_id=cp.id,
                  step=Step.INQUIRY, **v)
    own = await _existing(db, user, body.existing_admission_no)
    if own is not None:
        a.existing_student_id = own.id
        await _copy_from(db, a, own)
    db.add(a)
    await db.flush()
    await record(db, "admissions.inquiry", actor=user, entity_type="applicant", entity_id=str(a.id),
                 summary=f"Inquiry {a.application_no}: {a.full_name} for {cls.name}{' ' + g.name if g else ''} ({sess.name}, {cp.name})", request=request)
    return {"id": str(a.id), "application_no": a.application_no}


async def _applicant(db: AsyncSession, user: User, applicant_id: uuid.UUID) -> Applicant:
    a = await db.get(Applicant, applicant_id)
    if a is None or not sv.in_scope(user, a.campus_id):
        raise NotFound("That applicant is not there (or is on a campus you do not look after).")
    return a


async def _what_is_missing(db: AsyncSession, a: Applicant) -> list[str]:
    """What the form still needs before it is complete (the same as the admission form, plus Matric marks for Class 11)."""
    cls = await db.get(SchoolClass, a.class_id)
    first = a.class_id == await st._first_class_id(db)
    need = [("full_name", "name"), ("gender", "gender"), ("date_of_birth", "date of birth"), ("b_form", "B-Form number"), ("photo", "photo"),
            ("guardian_cnic", "father's / guardian's CNIC"), ("father_name", "father's name"), ("mobile", "mobile number")]
    if not first:
        need.append(("previous_school", "previous school"))
    if cls and cls.stage == MERIT_STAGE:
        need += [("matric_obtained", "Matric marks obtained"), ("matric_total", "Matric total marks")]
    missing = [label for k, label in need if getattr(a, k) in (None, "")]
    if a.guardian_relation != "Father" and not a.guardian_name:
        missing.append("guardian's name")
    return missing


def _out(a: Applicant, cls: SchoolClass | None, g: ClassGroup | None, cp: Campus | None, sess: Session | None) -> dict:
    return {"id": str(a.id), "application_no": a.application_no, "full_name": a.full_name, "father_name": a.father_name, "mobile": a.mobile,
            "class": cls.name if cls else "", "group": g.name if g else None, "campus": cp.name if cp else "", "session": sess.name if sess else "",
            "step": a.step, "test_marks": float(a.test_marks) if a.test_marks is not None else None,
            "interview_marks": float(a.interview_marks) if a.interview_marks is not None else None, "has_photo": bool(a.photo)}


@router.get("/applicants", summary="Applicants: search by name, application no., father or mobile; filter by session, class, campus and step")
async def list_applicants(session_id: uuid.UUID | None = None, class_id: uuid.UUID | None = None, campus_id: uuid.UUID | None = None, step: str = "",
                          q: str = "", page: int = 1, size: int = 50, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    size = max(1, min(size, 200))
    query = (select(Applicant, SchoolClass, ClassGroup, Campus, Session).join(SchoolClass, SchoolClass.id == Applicant.class_id)
             .join(Campus, Campus.id == Applicant.campus_id).join(Session, Session.id == Applicant.session_id)
             .outerjoin(ClassGroup, ClassGroup.id == Applicant.group_id))
    scope = sv.campus_scope(user)
    if scope is not None:
        query = query.where(Applicant.campus_id.in_(scope or {uuid.UUID(int=0)}))
    for col, val in ((Applicant.session_id, session_id), (Applicant.class_id, class_id), (Applicant.campus_id, campus_id)):
        if val:
            query = query.where(col == val)
    if step in Step.ALL:
        query = query.where(Applicant.step == step)
    term = sv.clean(q)
    if term:
        like = f"%{term}%"
        digits = "".join(ch for ch in term if ch.isdigit())
        conds: list = [Applicant.full_name.ilike(like), Applicant.application_no.ilike(like), Applicant.father_name.ilike(like)]
        if len(digits) >= 4:
            conds.append(Applicant.mobile.contains(digits[-10:]))
        query = query.where(or_(*conds))
    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    rows = (await db.execute(query.order_by(Applicant.created_at.desc()).offset((max(page, 1) - 1) * size).limit(size))).all()
    counts = dict((await db.execute(select(Applicant.step, func.count()).where(*(
        [Applicant.campus_id.in_(scope or {uuid.UUID(int=0)})] if scope is not None else [])).group_by(Applicant.step))).all())
    return {"total": total, "counts": counts, "items": [_out(a, c, g, cp, s) for a, c, g, cp, s in rows]}


@router.get("/applicants/{applicant_id}", summary="One applicant: the whole form, what is still missing, marks and merit")
async def get_applicant(applicant_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    a = await _applicant(db, user, applicant_id)
    cls = await db.get(SchoolClass, a.class_id)
    g = await db.get(ClassGroup, a.group_id) if a.group_id else None
    cp, sess = await db.get(Campus, a.campus_id), await db.get(Session, a.session_id)
    setting = await _setting(db, a.session_id, a.class_id)
    own = await db.get(Student, a.existing_student_id) if a.existing_student_id else None
    out = {**_out(a, cls, g, cp, sess), **{k: getattr(a, k) for k in STUDENT_FIELDS + FAMILY_FIELDS},
           "date_of_birth": a.date_of_birth.isoformat() if a.date_of_birth else "", "session_id": str(a.session_id), "class_id": str(a.class_id),
           "group_id": str(a.group_id) if a.group_id else None, "campus_id": str(a.campus_id), "how_heard": a.how_heard, "notes": a.notes,
           "closed_reason": a.closed_reason, "matric_obtained": a.matric_obtained, "matric_total": a.matric_total,
           "existing_admission_no": own.admission_no if own else "", "student_id": str(a.student_id) if a.student_id else None,
           "missing": await _what_is_missing(db, a), "merit_class": bool(cls and cls.stage == MERIT_STAGE),
           "test_total": setting.test_total if setting else None, "interview_total": setting.interview_total if setting else None,
           "test_when": setting.test_when if setting else "", "test_place": setting.test_place if setting else "",
           "admitted_section_id": str(a.admitted_section_id) if a.admitted_section_id else None}
    out["result"] = _result(a, setting, out["merit_class"])
    return out


def _result(a: Applicant, setting: AdmissionClass | None, merit: bool) -> dict:
    """Passed the test? (33%), Matric passed? (Class 11), the merit score (Class 11)."""
    tt, it = (setting.test_total, setting.interview_total) if setting else (None, None)
    test_pct, int_pct, mat_pct = _pct(a.test_marks, tt), _pct(a.interview_marks, it), _pct(a.matric_obtained, a.matric_total)
    problems = []
    if tt and test_pct is not None and test_pct < PASS_PERCENT:
        problems.append(f"entry test below {PASS_PERCENT}%")
    if merit and mat_pct is not None and mat_pct < PASS_PERCENT:
        problems.append("Matric not passed")
    waiting = [w for w, need, have in (("entry test marks", tt, a.test_marks), ("interview marks", it, a.interview_marks)) if need and have is None]
    score = None
    if merit and not waiting and None not in (mat_pct, test_pct, int_pct):
        w1, w2, w3 = MERIT_WEIGHTS
        score = round((mat_pct * w1 + test_pct * w2 + int_pct * w3) / 100.0, 2)   # type: ignore[operator]
    return {"test_percent": round(test_pct, 1) if test_pct is not None else None, "matric_percent": round(mat_pct, 1) if mat_pct is not None else None,
            "interview_percent": round(int_pct, 1) if int_pct is not None else None, "waiting_for": waiting, "problems": problems,
            "can_admit": a.step in (Step.FORM, Step.TESTED) and not waiting and not problems, "merit_score": score}


@router.put("/applicants/{applicant_id}", summary="Change the applicant's form (it stays complete once complete: missing details are refused then)")
async def change_applicant(applicant_id: uuid.UUID, body: ApplicantIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    a = await _applicant(db, user, applicant_id)
    if a.step in (Step.ADMITTED, Step.CLOSED):
        raise ValidationFailed("This application is finished: reopen it first (a closed one), or change the student's record.")
    sess, cls, g, cp = await _place(db, user, body)
    v = _fields(body)
    changed = [k.replace("_", " ") for k, val in v.items() if getattr(a, k) != val]
    for k, val in v.items():
        setattr(a, k, val)
    a.session_id, a.class_id, a.group_id, a.campus_id = sess.id, cls.id, g.id if g else None, cp.id
    own = await _existing(db, user, body.existing_admission_no)
    a.existing_student_id = own.id if own else None
    if own is not None:
        await _copy_from(db, a, own)
    if a.step != Step.INQUIRY:
        missing = await _what_is_missing(db, a)
        if missing:
            raise ValidationFailed("The form is complete, so these cannot be left empty: " + ", ".join(missing) + ".")
    if changed:
        await record(db, "admissions.change", actor=user, entity_type="applicant", entity_id=str(a.id),
                     summary=f"{a.application_no} {a.full_name}: changed " + ", ".join(changed[:12]), request=request)
    return {"ok": True, "changed": changed}


@router.post("/applicants/{applicant_id}/complete", summary="Mark the form complete (everything needed is there): ready for the test")
async def complete(applicant_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    a = await _applicant(db, user, applicant_id)
    if a.step != Step.INQUIRY:
        raise ValidationFailed("The form is already complete.")
    missing = await _what_is_missing(db, a)
    if missing:
        raise ValidationFailed("Still needed: " + ", ".join(missing) + ".", details={"missing": missing})
    dup = (await db.execute(select(Student).where(Student.b_form == a.b_form, Student.id != a.existing_student_id))).scalar_one_or_none() \
        if a.b_form else None
    if dup is not None:
        raise Conflict(f"A student with this B-Form number is already on record: {dup.admission_no} {dup.full_name}. "
                       "If it is them, write their admission number in 'Already a student here'.")
    a.step = Step.FORM
    setting = await _setting(db, a.session_id, a.class_id)
    await _maybe_tested(a, setting)
    await record(db, "admissions.form", actor=user, entity_type="applicant", entity_id=str(a.id),
                 summary=f"{a.application_no} {a.full_name}: form complete", request=request)
    return {"ok": True, "step": a.step}


async def _maybe_tested(a: Applicant, setting: AdmissionClass | None) -> None:
    """FORM -> TESTED once every mark the class asks for is in."""
    if a.step != Step.FORM or setting is None or not (setting.test_total or setting.interview_total):
        return
    if (setting.test_total is None or a.test_marks is not None) and (setting.interview_total is None or a.interview_marks is not None):
        a.step = Step.TESTED


# ------------------------------------------------------------------ marks: staff, and the teachers chosen for the class
async def _may_mark(db: AsyncSession, user: User, a: Applicant) -> AdmissionClass:
    setting = await _setting(db, a.session_id, a.class_id)
    if setting is None or not (setting.test_total or setting.interview_total):
        raise ValidationFailed("This class has no entry test or interview (Admissions → Settings).")
    if any(r in user.role_codes for r in (Role.ADMIN, Role.PRINCIPAL)) or (Role.CAMPUS_HEAD in user.role_codes and sv.in_scope(user, a.campus_id)):
        return setting
    is_examiner = (await db.execute(select(Examiner).where(Examiner.admission_class_id == setting.id, Examiner.user_id == user.id))).scalar_one_or_none()
    if is_examiner is None:
        raise NotAllowed("You are not an examiner for this class's admission test.")
    return setting


class MarksIn(BaseModel):
    test_marks: Decimal | None = Field(default=None, ge=0, max_digits=6, decimal_places=2)
    interview_marks: Decimal | None = Field(default=None, ge=0, max_digits=6, decimal_places=2)


@router.put("/applicants/{applicant_id}/marks", summary="Entry test and interview marks (out of the class's totals)")
async def set_marks(applicant_id: uuid.UUID, body: MarksIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(markers)) -> dict:
    a = await db.get(Applicant, applicant_id)
    if a is None:
        raise NotFound("That applicant is not there.")
    setting = await _may_mark(db, user, a)
    if a.step not in (Step.FORM, Step.TESTED):
        raise ValidationFailed("Marks are entered once the form is complete, and before admission.")
    for what, val, total in (("entry test", body.test_marks, setting.test_total), ("interview", body.interview_marks, setting.interview_total)):
        if val is not None and total is None:
            raise ValidationFailed(f"This class has no {what}.")
        if val is not None and total is not None and val > total:
            raise ValidationFailed(f"The {what} is out of {total}.")
    before = (a.test_marks, a.interview_marks)
    a.test_marks, a.interview_marks = body.test_marks, body.interview_marks
    if a.step == Step.TESTED and ((setting.test_total and a.test_marks is None) or (setting.interview_total and a.interview_marks is None)):
        a.step = Step.FORM
    await _maybe_tested(a, setting)
    await record(db, "admissions.marks", actor=user, entity_type="applicant", entity_id=str(a.id),
                 summary=f"{a.application_no} {a.full_name}: marks " + ", ".join(
                     f"{w} {v if v is not None else '-'}" for w, v in (("test", a.test_marks), ("interview", a.interview_marks))) +
                 (f" (were {before[0] if before[0] is not None else '-'}, {before[1] if before[1] is not None else '-'})" if before != (None, None) else ""),
                 request=request)
    return {"ok": True, "step": a.step}


@router.get("/marking", summary="Applicants whose test or interview this person marks (examiners: their classes; staff: their campuses)")
async def marking(session_id: uuid.UUID | None = None, class_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db),
                  user: User = Depends(markers)) -> dict:
    all_classes = any(r in user.role_codes for r in (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD))
    q = (select(Applicant, AdmissionClass, SchoolClass, ClassGroup, Campus).join(AdmissionClass, (AdmissionClass.session_id == Applicant.session_id)
                                                                                   & (AdmissionClass.class_id == Applicant.class_id))
         .join(SchoolClass, SchoolClass.id == Applicant.class_id).join(Campus, Campus.id == Applicant.campus_id)
         .outerjoin(ClassGroup, ClassGroup.id == Applicant.group_id).where(Applicant.step.in_((Step.FORM, Step.TESTED)))
         .where(or_(AdmissionClass.test_total.is_not(None), AdmissionClass.interview_total.is_not(None))))
    if not all_classes:
        q = q.join(Examiner, (Examiner.admission_class_id == AdmissionClass.id) & (Examiner.user_id == user.id))
    elif Role.ADMIN not in user.role_codes and Role.PRINCIPAL not in user.role_codes:
        q = q.where(Applicant.campus_id.in_(sv.campus_scope(user) or {uuid.UUID(int=0)}))
    if session_id:
        q = q.where(Applicant.session_id == session_id)
    if class_id:
        q = q.where(Applicant.class_id == class_id)
    rows = (await db.execute(q.order_by(SchoolClass.position, Applicant.application_no))).all()
    return {"items": [{"id": str(a.id), "application_no": a.application_no, "full_name": a.full_name, "father_name": a.father_name,
                       "class": c.name + (" " + g.name if g else ""), "campus": cp.name, "step": a.step, "test_total": s.test_total,
                       "interview_total": s.interview_total, "test_marks": float(a.test_marks) if a.test_marks is not None else None,
                       "interview_marks": float(a.interview_marks) if a.interview_marks is not None else None} for a, s, c, g, cp in rows]}


# ------------------------------------------------------------------ admit, close, reopen
class AdmitApplicantIn(BaseModel):
    section_id: uuid.UUID
    over_capacity: bool = False


@router.post("/applicants/{applicant_id}/admit", summary="Admit the applicant into a section of their class (current or next session)")
async def admit_applicant(applicant_id: uuid.UUID, body: AdmitApplicantIn, request: Request, db: AsyncSession = Depends(get_db),
                          user: User = Depends(staff)) -> dict:
    a = await _applicant(db, user, applicant_id)
    setting = await _setting(db, a.session_id, a.class_id)
    cls = await db.get(SchoolClass, a.class_id)
    res = _result(a, setting, bool(cls and cls.stage == MERIT_STAGE))
    if a.step == Step.INQUIRY:
        raise ValidationFailed("Complete the form first.")
    if not res["can_admit"]:
        raise ValidationFailed("Not ready to admit: " + ", ".join(res["waiting_for"] + res["problems"]) + ".")
    sec, sess, scls = await st._section(db, user, body.section_id, allow_next=True)
    if sess.id != a.session_id or scls.id != a.class_id or (a.group_id and sec.group_id != a.group_id):
        raise ValidationFailed("Choose a section of the class (and group) and session the applicant applied for.")
    g = await db.get(ClassGroup, sec.group_id) if sec.group_id else None
    note = f" from application {a.application_no}"
    if a.existing_student_id:                                             # one of the school's own students
        own = await db.get(Student, a.existing_student_id)
        if own is None:
            raise NotFound("Their student record is not there any more.")
        a.step, a.student_id, a.admitted_section_id = Step.ADMITTED, own.id, sec.id
        if sess.is_current:                                              # moved now; a next-session place is taken at promotion
            own.section_id, own.campus_id, own.roll_no = sec.id, sec.campus_id, None
            await db.flush()
            own.roll_no = await sv.next_roll(db, sec.id)
        await record(db, "admissions.admit", actor=user, entity_type="applicant", entity_id=str(a.id),
                     summary=f"{a.application_no}: {own.admission_no} {own.full_name} admitted to {st._label(scls, g, sec)} ({sess.name})", request=request)
        return {"id": str(own.id), "admission_no": own.admission_no, "existing": True, "moved_now": sess.is_current, "section": st._label(scls, g, sec),
                "roll_no": own.roll_no, "parent_sign_in": None, "student_sign_in": None, "siblings": []}
    if a.date_of_birth is None:                                           # a complete form has it; kept for safety
        raise ValidationFailed("The date of birth is missing.")
    sin = st.StudentIn(**{k: getattr(a, k) for k in STUDENT_FIELDS}, date_of_birth=a.date_of_birth)
    fin = st.FamilyIn(**{k: getattr(a, k) for k in FAMILY_FIELDS})
    v = st._check_student(sin, first_class=a.class_id == await st._first_class_id(db))
    fv = st._check_family(fin)
    out = await st.admit_checked(db, user, request, sec, sess, scls, v, fv, admitted_on=None, over_capacity=body.over_capacity, note=note)
    a.step, a.student_id, a.admitted_section_id = Step.ADMITTED, uuid.UUID(out["id"]), sec.id
    return {**out, "existing": False}


class CloseIn(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


@router.post("/applicants/{applicant_id}/close", summary="Not admitted: withdrew, failed the test, did not come ... (with the reason)")
async def close(applicant_id: uuid.UUID, body: CloseIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    a = await _applicant(db, user, applicant_id)
    if a.step in (Step.ADMITTED, Step.CLOSED):
        raise ValidationFailed("This application is already finished.")
    a.closed_reason, a.step = sv.clean(body.reason), Step.CLOSED
    await record(db, "admissions.close", actor=user, entity_type="applicant", entity_id=str(a.id),
                 summary=f"{a.application_no} {a.full_name}: closed ({a.closed_reason})", request=request)
    return {"ok": True}


@router.post("/applicants/{applicant_id}/reopen", summary="Open a closed application again, at the step it had reached")
async def reopen(applicant_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    a = await _applicant(db, user, applicant_id)
    if a.step != Step.CLOSED:
        raise ValidationFailed("Only a closed application can be opened again.")
    a.step, a.closed_reason = (Step.INQUIRY if await _what_is_missing(db, a) else Step.FORM), ""
    await _maybe_tested(a, await _setting(db, a.session_id, a.class_id))
    await record(db, "admissions.reopen", actor=user, entity_type="applicant", entity_id=str(a.id),
                 summary=f"{a.application_no} {a.full_name}: opened again", request=request)
    return {"ok": True, "step": a.step}


@router.get("/applicants/{applicant_id}/photo", summary="The applicant's photo")
async def applicant_photo(applicant_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(staff)):
    a = await _applicant(db, user, applicant_id)
    p = sv.photo_path(a.photo)
    if p is None:
        raise NotFound("No photo.")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"})


# ------------------------------------------------------------------ the Class 11 merit list
@router.get("/merit", summary="The Class 11 merit list for one group at one campus: rank, score, and who is within the seats")
async def merit(session_id: uuid.UUID, campus_id: uuid.UUID, group_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    if not sv.in_scope(user, campus_id):
        raise NotAllowed("That campus is not one you look after.")
    g = await db.get(ClassGroup, group_id)
    cls = await db.get(SchoolClass, g.class_id) if g else None
    if g is None or cls is None or cls.stage != MERIT_STAGE:
        raise ValidationFailed("The merit list is for a Class 11 group.")
    setting = await _setting(db, session_id, cls.id)
    seats_row = (await db.execute(select(Seats).where(Seats.session_id == session_id, Seats.campus_id == campus_id, Seats.group_id == group_id))).scalar_one_or_none()
    seats = seats_row.seats if seats_row else 0
    apps = (await db.execute(select(Applicant).where(Applicant.session_id == session_id, Applicant.campus_id == campus_id, Applicant.group_id == group_id,
                                                     Applicant.step.in_((Step.FORM, Step.TESTED, Step.ADMITTED))))).scalars().all()
    ranked, others = [], []
    for a in apps:
        r = _result(a, setting, True)
        row = {"id": str(a.id), "application_no": a.application_no, "full_name": a.full_name, "father_name": a.father_name, "step": a.step,
               "matric": f"{a.matric_obtained}/{a.matric_total}" if a.matric_total else "", **r}
        if r["merit_score"] is not None and not r["problems"]:
            ranked.append((a, row))
        else:
            row["why"] = ", ".join(r["problems"] + r["waiting_for"]) or "not complete"
            others.append(row)
    # a tie goes to the higher Matric marks (as a percentage, so 1100 and 1200 totals compare fairly), then the older candidate
    ranked.sort(key=lambda x: (-x[1]["merit_score"], -(x[1]["matric_percent"] or 0), x[0].date_of_birth or __import__("datetime").date.max))
    out = []
    for i, (a, row) in enumerate(ranked, 1):
        out.append({**row, "rank": i, "within_seats": i <= seats})
    admitted = sum(1 for _, r in ranked if r["step"] == Step.ADMITTED)
    return {"class": cls.name, "group": g.name, "seats": seats, "admitted": admitted, "weights": MERIT_WEIGHTS, "pass_percent": PASS_PERCENT,
            "test_total": setting.test_total if setting else None, "interview_total": setting.interview_total if setting else None,
            "ranked": out, "not_ranked": others}
