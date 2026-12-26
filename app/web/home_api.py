"""What each person's home page shows (step 2 of the audit's plan). Owner's decisions (December 2026):
- school admin and principal: the setup checklist (admins, until it is done), the school's numbers by campus,
  admissions waiting, and recent activity (admins: the audit log is theirs)
- accounts: the students and admissions numbers (fee tiles come with Fees)
- teacher: the test marks waiting and the classes they examine
- parent: a card for each child; student: their own card (fees, attendance and results tiles come with those parts)
Campus heads see their own campus only, as everywhere."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy import distinct, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.admissions.models import AdmissionClass, Applicant, Examiner, Seats, Step
from app.audit.models import AuditEvent
from app.attendance.router import home_numbers as attendance_numbers, student_summary, teacher_today
from app.fees.payments import child_fees, home_numbers
from app.exams.router import child_results
from app.timetable.router import child_diary_count, lessons_today
from app.staff.router import home_numbers as staff_numbers
from app.auth.models import Role, User
from app.core.db import get_db
from app.core.deps import ready_user
from app.core.errors import NotFound
from app.school.models import Campus, ClassGroup, School, SchoolClass, Section, Session
from app.students import service as sv
from app.students.models import Family, Status, Student

router = APIRouter(prefix="/api/v1/home", tags=["home"])
NONE = uuid.UUID(int=0)

# The setup checklist: (key, title, what it is, where to do it, how to do it)
STEPS = [
    ("school", "School details", "Name, address, board and logo: printed on slips and certificates.", "/admin/setup#school",
     "School setup → The school: type the name and address, choose the logo, press Save."),
    ("campus", "Campuses", "Each building or branch: students, sections and fees belong to one.", "/admin/setup#campuses",
     "School setup → Campuses: add each campus by name (one is enough for a single building)."),
    ("session", "Current session", "The school year, e.g. 2026-27, with its first and last day.", "/admin/setup#sessions",
     "School setup → Sessions: add the year with its dates and make it current."),
    ("classes", "Classes", "Your classes in order, from the first (e.g. Playgroup) up.", "/admin/setup#classes",
     "School setup → Classes: add each class with its stage; groups such as Science are added for Classes 9 to 12."),
    ("subjects", "Subjects", "Each class's subjects with total, pass and practical marks.", "/admin/setup#subjects",
     "School setup → Subjects: choose a class and add its subjects."),
    ("sections", "Sections", "How many sections (A, B, C) each class has this session, on each campus.", "/admin/setup#sections",
     "School setup → Sections: choose the campus, type the number of sections for each class, press Save."),
    ("students", "Students", "Admit new students, or upload those already at the school from Excel.", "/students/upload",
     "Students → Upload from Excel for the students you have now; Students → Admit a student for each new one."),
]


def _scope_filter(col, scope):
    return [] if scope is None else [col.in_(scope or {NONE})]


async def _setup(db: AsyncSession) -> dict:
    from app.school.router import overview

    gaps = set((await overview(None, db, None))["missing_keys"])  # type: ignore[arg-type]
    school = await db.get(School, 1)
    if school is None or not (school.name and school.address):
        gaps.add("school")
    if not (await db.execute(select(Student.id).limit(1))).first():
        gaps.add("students")
    steps = [{"key": k, "title": t, "text": x, "link": link, "how": how, "done": k not in gaps} for k, t, x, link, how in STEPS]
    return {"done": sum(s["done"] for s in steps), "total": len(steps), "steps": steps}


async def _numbers(db: AsyncSession, user: User) -> dict:
    scope = sv.campus_scope(user)
    cur = (await db.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    first = date.today().replace(day=1)
    active = [Student.status == Status.ACTIVE, *_scope_filter(Student.campus_id, scope)]
    students = (await db.execute(select(func.count()).select_from(Student).where(*active))).scalar_one()
    families = (await db.execute(select(func.count(distinct(Student.family_id))).where(*active))).scalar_one()
    new = (await db.execute(select(func.count()).select_from(Student).where(*active, Student.admitted_on >= first))).scalar_one()
    no_photo = (await db.execute(select(func.count()).select_from(Student).where(*active, Student.photo == ""))).scalar_one()
    sections = (await db.execute(select(func.count()).select_from(Section).where(Section.session_id == (cur.id if cur else NONE),
                                                                                  *_scope_filter(Section.campus_id, scope)))).scalar_one()
    by = dict((await db.execute(select(Student.campus_id, func.count()).where(*active).group_by(Student.campus_id))).all())
    girls = dict((await db.execute(select(Student.campus_id, func.count()).where(*active, Student.gender == "F").group_by(Student.campus_id))).all())
    campuses = [{"name": c.name, "students": by.get(c.id, 0), "girls": girls.get(c.id, 0)}
                for c in (await db.execute(select(Campus).order_by(Campus.position, Campus.name))).scalars() if scope is None or c.id in scope]
    return {"session": cur.name if cur else None, "students": students, "families": families, "sections": sections, "new_this_month": new,
            "no_photo": no_photo, "campuses": campuses}


async def _admissions(db: AsyncSession, user: User) -> dict:
    scope = sv.campus_scope(user)
    where = _scope_filter(Applicant.campus_id, scope)
    counts = dict((await db.execute(select(Applicant.step, func.count()).where(*where).group_by(Applicant.step))).all())
    # waiting for marks: forms complete in classes that hold a test or interview, with a mark still missing
    waiting_marks = (await db.execute(
        select(func.count()).select_from(Applicant).join(AdmissionClass, (AdmissionClass.session_id == Applicant.session_id)
                                                          & (AdmissionClass.class_id == Applicant.class_id))
        .where(*where, Applicant.step == Step.FORM, or_(AdmissionClass.test_total.is_not(None), AdmissionClass.interview_total.is_not(None))))).scalar_one()
    offered = 0
    from app.admissions.router import merit

    for s in (await db.execute(select(Seats).where(Seats.seats > 0, *_scope_filter(Seats.campus_id, scope)))).scalars():
        try:
            m = await merit(s.session_id, s.campus_id, s.group_id, db, user)
        except Exception:      # a group without settings yet: nothing offered there
            continue
        offered += sum(1 for r in m["ranked"] if r["within_seats"] and r["step"] != Step.ADMITTED)
    return {"inquiries": counts.get(Step.INQUIRY, 0), "forms": counts.get(Step.FORM, 0), "waiting_marks": waiting_marks,
            "tested": counts.get(Step.TESTED, 0), "offered": offered, "admitted": counts.get(Step.ADMITTED, 0)}


async def _activity(db: AsyncSession) -> list[dict]:
    rows = (await db.execute(select(AuditEvent).where(~AuditEvent.action.in_(("auth.sign_in", "auth.sign_out", "auth.sign_in_failed")))
                             .order_by(AuditEvent.at.desc()).limit(8))).scalars().all()
    return [{"at": e.at.isoformat(), "who": e.actor_name, "summary": e.summary} for e in rows]


async def _teacher(db: AsyncSession, user: User) -> dict:
    rows = (await db.execute(select(AdmissionClass, SchoolClass, Session).join(Examiner, Examiner.admission_class_id == AdmissionClass.id)
                             .join(SchoolClass, SchoolClass.id == AdmissionClass.class_id).join(Session, Session.id == AdmissionClass.session_id)
                             .where(Examiner.user_id == user.id).order_by(SchoolClass.position))).all()
    out, waiting = [], 0
    for a, c, s in rows:
        apps = (await db.execute(select(Applicant).where(Applicant.session_id == a.session_id, Applicant.class_id == a.class_id,
                                                         Applicant.step.in_((Step.FORM, Step.TESTED))))).scalars().all()
        todo = sum(1 for x in apps if (a.test_total and x.test_marks is None) or (a.interview_total and x.interview_marks is None))
        waiting += todo
        out.append({"class": c.name, "session": s.name, "when": a.test_when, "place": a.test_place, "applicants": len(apps), "to_mark": todo})
    return {"to_mark": waiting, "classes": out}


async def _child_card(db: AsyncSession, s: Student) -> dict:
    sec = await db.get(Section, s.section_id) if s.section_id else None
    cls = await db.get(SchoolClass, sec.class_id) if sec else None
    g = await db.get(ClassGroup, sec.group_id) if sec and sec.group_id else None
    cp = await db.get(Campus, s.campus_id)
    return {"id": str(s.id), "name": s.full_name, "admission_no": s.admission_no, "status": s.status, "status_label": Status.LABELS[s.status],
            "class": (cls.name + (" " + g.name if g else "")) if cls else None, "section": sec.letter if sec else None, "roll_no": s.roll_no,
            "campus": cp.name if cp else "", "has_photo": bool(s.photo), "gender": s.gender, "fees": await child_fees(db, s.id),
            "attendance": await student_summary(db, s), "results": await child_results(db, s), "diary_today": await child_diary_count(db, s)}


@router.get("", summary="What this person's home page shows")
async def home(db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    roles = set(user.role_codes)
    out: dict = {"name": user.full_name, "roles": sorted(roles), "now": datetime.now(timezone.utc).isoformat()}
    staff = roles & {Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.ACCOUNTS}
    if Role.ADMIN in roles:
        out["setup"] = await _setup(db)
        out["activity"] = await _activity(db)
    if staff:
        out["numbers"] = await _numbers(db, user)
        out["admissions"] = await _admissions(db, user)
        out["fees"] = await home_numbers(db, user)
        if roles & {Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD}:
            out["attendance"] = await attendance_numbers(db, user)
            out["staff_today"] = await staff_numbers(db, user)
    if Role.TEACHER in roles:
        out["teacher"] = await _teacher(db, user)
        out["roll_calls"] = await teacher_today(db, user)
        out["lessons"] = await lessons_today(db, user)
    kids: list[Student] = []
    if Role.PARENT in roles:
        fams = (await db.execute(select(Family.id).where(Family.parent_user_id == user.id))).scalars().all()
        if fams:
            kids += (await db.execute(select(Student).where(Student.family_id.in_(fams)).order_by(Student.date_of_birth))).scalars().all()
    if Role.STUDENT in roles:
        kids += [s for s in (await db.execute(select(Student).where(Student.user_id == user.id))).scalars() if s not in kids]
    if Role.PARENT in roles or Role.STUDENT in roles:
        out["children"] = [await _child_card(db, s) for s in kids]
    return out


@router.get("/photo/{student_id}", summary="A child's photo, for their parent or for the student")
async def child_photo(student_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)):
    s = await db.get(Student, student_id)
    fam = await db.get(Family, s.family_id) if s else None
    if s is None or not (s.user_id == user.id or (fam is not None and fam.parent_user_id == user.id) or sv.in_scope(user, s.campus_id)
                         and set(user.role_codes) & set(sv.STAFF)):
        raise NotFound("No photo.")
    p = sv.photo_path(s.photo)
    if p is None:
        raise NotFound("No photo.")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"})
