"""Students (Phase 1a): admit, find, see and change a student, their family and sign-ins. School admins, the principal and
accounts work on every campus; a campus head on their own campus only. Every change is in the audit log."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth.models import Role, User
from app.core.config import settings
from app.core.db import get_db
from app.core.deps import require
from app.core.errors import Conflict, NotAllowed, NotFound, ValidationFailed
from app.school.models import Campus, ClassGroup, School, SchoolClass, Section, Session
from app.students import service as sv
from app.students.models import BLOOD_GROUPS, GENDERS, RELATIONS, Family, Status, Student

router = APIRouter(prefix="/api/v1/students", tags=["students"])
staff = require(*sv.STAFF)


def today() -> date:
    return datetime.now(ZoneInfo(settings.institute_timezone)).date()


# ------------------------------------------------------------------ what the forms need
async def _places(db: AsyncSession, user: User, session_id: uuid.UUID | None = None) -> list[dict]:
    """The sections of the current session this person may admit into, with their class, group, campus and how full."""
    cur = (await db.execute(select(Session).where(Session.is_current))).scalar_one_or_none() if session_id is None else await db.get(Session, session_id)
    if cur is None:
        return []
    q = (select(Section, SchoolClass, ClassGroup, Campus).join(SchoolClass, SchoolClass.id == Section.class_id)
         .join(Campus, Campus.id == Section.campus_id).outerjoin(ClassGroup, ClassGroup.id == Section.group_id)
         .where(Section.session_id == cur.id).order_by(Campus.position, Campus.name, SchoolClass.position, ClassGroup.position, Section.letter))
    scope = sv.campus_scope(user)
    if scope is not None:
        q = q.where(Section.campus_id.in_(scope or {uuid.UUID(int=0)}))
    rows = (await db.execute(q)).all()
    counts = dict((await db.execute(select(Student.section_id, func.count()).where(Student.status == Status.ACTIVE).group_by(Student.section_id))).all())
    return [{"id": str(s.id), "label": _label(c, g, s), "class_id": str(c.id), "class": c.name, "group": g.name if g else None, "letter": s.letter,
             "campus_id": str(cp.id), "campus": cp.name, "capacity": s.capacity, "students": counts.get(s.id, 0)} for s, c, g, cp in rows]


def _label(c: SchoolClass, g: ClassGroup | None, s: Section) -> str:
    return f"{c.name}{' ' + g.name if g else ''} - {s.letter}"


async def _first_class_id(db: AsyncSession) -> uuid.UUID | None:
    return (await db.execute(select(SchoolClass.id).order_by(SchoolClass.position, SchoolClass.name).limit(1))).scalar_one_or_none()


@router.get("/options", summary="What the admission form and the student list need: sections, campuses, classes, choices")
async def options(db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    school = await db.get(School, 1)
    cur = (await db.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    places = await _places(db, user)
    scope = sv.campus_scope(user)
    campuses = (await db.execute(select(Campus).order_by(Campus.position, Campus.name))).scalars().all()
    classes = (await db.execute(select(SchoolClass).order_by(SchoolClass.position, SchoolClass.name))).scalars().all()
    return {"session": {"id": str(cur.id), "name": cur.name} if cur else None, "sections": places,
            "campuses": [{"id": str(c.id), "name": c.name} for c in campuses if scope is None or c.id in scope],
            "classes": [{"id": str(c.id), "name": c.name} for c in classes],
            "first_class_id": str(await _first_class_id(db) or "") or None,
            "students_sign_in": bool(school and school.students_sign_in), "today": today().isoformat(),
            "makes_challans": bool({Role.ADMIN, Role.ACCOUNTS} & set(user.role_codes)),
            "genders": GENDERS, "blood_groups": BLOOD_GROUPS, "relations": RELATIONS, "statuses": Status.LABELS}


# ------------------------------------------------------------------ the family, found by CNIC
async def _children(db: AsyncSession, f: Family) -> list[dict]:
    rows = (await db.execute(select(Student).where(Student.family_id == f.id).order_by(Student.date_of_birth, Student.admission_no))).scalars().all()
    return [{"id": str(s.id), "admission_no": s.admission_no, "full_name": s.full_name, "status": s.status} for s in rows]


async def _family_out(db: AsyncSession, f: Family) -> dict:
    return {"id": str(f.id), **{k: getattr(f, k) for k in ("guardian_cnic", "father_name", "guardian_relation", "guardian_name", "mother_name",
                                                         "mother_cnic", "mobile", "mobile2", "address")},
            "parent_sign_in": f.parent_user_id is not None, "children": await _children(db, f)}


@router.get("/families/lookup", summary="The family with this guardian CNIC, if there is one (to fill the form and show siblings)")
async def family_lookup(cnic: str, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    f = (await db.execute(select(Family).where(Family.guardian_cnic == sv.id_number(cnic, "CNIC")))).scalar_one_or_none()
    return {"family": await _family_out(db, f) if f else None}


# ------------------------------------------------------------------ the photo (sent first; the form then names it)
@router.post("/photos", status_code=201, summary="A student's photo: checked, turned upright, made small; its name goes in the form")
async def upload_photo(file: UploadFile = File(...), user: User = Depends(staff)) -> dict:
    data = await file.read(sv.MAX_PHOTO + 1)
    return {"photo": sv.save_photo(data)}


@router.get("/{student_id}/photo", summary="The student's photo")
async def photo(student_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(staff)):
    s = await _student(db, user, student_id)
    p = sv.photo_path(s.photo)
    if p is None:
        raise NotFound("No photo.")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"})


# ------------------------------------------------------------------ admit
class FamilyIn(BaseModel):
    guardian_cnic: str = Field(max_length=20)
    father_name: str = Field(min_length=3, max_length=120)
    guardian_relation: str = Field(default="Father", max_length=20)
    guardian_name: str = Field(default="", max_length=120)
    mother_name: str = Field(default="", max_length=120)
    mother_cnic: str = Field(default="", max_length=20)
    mobile: str = Field(max_length=20)
    mobile2: str = Field(default="", max_length=20)
    address: str = Field(default="", max_length=250)


class StudentIn(BaseModel):
    full_name: str = Field(min_length=3, max_length=120)
    gender: str = Field(pattern="^(M|F)$")
    date_of_birth: date
    b_form: str = Field(max_length=20)
    religion: str = Field(default="Islam", max_length=30)
    nationality: str = Field(default="Pakistani", max_length=40)
    blood_group: str = Field(default="", max_length=3)
    medical_notes: str = Field(default="", max_length=500)
    previous_school: str = Field(default="", max_length=150)
    previous_class: str = Field(default="", max_length=40)
    previous_result: str = Field(default="", max_length=150)
    photo: str = Field(default="", max_length=80)


class AdmitIn(BaseModel):
    student: StudentIn
    family: FamilyIn
    section_id: uuid.UUID
    admitted_on: date | None = None
    over_capacity: bool = False          # the staff member saw "this section is full" and admits anyway


def _check_student(s: StudentIn, *, first_class: bool, photo_needed: bool = True) -> dict:
    v = {k: sv.clean(x) if isinstance(x, str) else x for k, x in s.model_dump().items()}
    v["b_form"] = sv.id_number(s.b_form, "B-Form number")
    if v["blood_group"] and v["blood_group"] not in BLOOD_GROUPS:
        raise ValidationFailed("Choose the blood group from the list, or leave it empty.")
    if not (date(1980, 1, 1) <= s.date_of_birth <= today()):
        raise ValidationFailed("The date of birth does not look right.")
    if (photo_needed or v["photo"]) and (not v["photo"] or sv.photo_path(v["photo"]) is None):
        raise ValidationFailed("Add the student's photo.")
    if not first_class and not v["previous_school"]:
        raise ValidationFailed("Write the previous school (it is needed for every class except the first).")
    return v


def _check_family(f: FamilyIn) -> dict:
    v = {k: sv.clean(x) for k, x in f.model_dump().items()}
    v["guardian_cnic"] = sv.id_number(f.guardian_cnic, "father's / guardian's CNIC")
    v["mother_cnic"] = sv.id_number(f.mother_cnic, "mother's CNIC", required=False)
    v["mobile"] = sv.mobile_number(f.mobile)
    v["mobile2"] = sv.mobile_number(f.mobile2, "second contact number", required=False)
    if v["guardian_relation"] not in RELATIONS:
        raise ValidationFailed("Choose the guardian's relation from the list.")
    if v["guardian_relation"] != "Father" and not v["guardian_name"]:
        raise ValidationFailed("Write the guardian's name (the guardian is not the father).")
    return v


async def next_session(db: AsyncSession) -> Session | None:
    """The session after the current one, if the school has set it up (admissions can be made into it)."""
    cur = (await db.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    if cur is None:
        return None
    return (await db.execute(select(Session).where(Session.starts_on > cur.starts_on).order_by(Session.starts_on).limit(1))).scalar_one_or_none()


async def _section(db: AsyncSession, user: User, section_id: uuid.UUID, *, allow_next: bool = False) -> tuple[Section, Session, SchoolClass]:
    sec = await db.get(Section, section_id)
    if sec is None:
        raise NotFound("That section is not there.")
    if not sv.in_scope(user, sec.campus_id):
        raise NotAllowed("That section is on a campus you do not look after.")
    sess = await db.get(Session, sec.session_id)
    nxt = await next_session(db) if allow_next else None
    if sess is None or not (sess.is_current or (nxt is not None and sess.id == nxt.id)):
        raise ValidationFailed("Students are placed in sections of the current session" + (" or the next one." if allow_next else "."))
    cls = await db.get(SchoolClass, sec.class_id)
    assert cls is not None
    return sec, sess, cls


async def _full(db: AsyncSession, sec: Section, exclude: uuid.UUID | None = None) -> str | None:
    if not sec.capacity:
        return None
    q = select(func.count()).select_from(Student).where(Student.section_id == sec.id, Student.status == Status.ACTIVE)
    if exclude:
        q = q.where(Student.id != exclude)
    n = (await db.execute(q)).scalar_one()
    return f"This section is full ({n} of {sec.capacity})." if n >= sec.capacity else None


async def _b_form_free(db: AsyncSession, b_form: str, exclude: uuid.UUID | None = None) -> None:
    q = select(Student).where(Student.b_form == b_form)
    if exclude:
        q = q.where(Student.id != exclude)
    other = (await db.execute(q)).scalar_one_or_none()
    if other:
        raise Conflict(f"A student with this B-Form number is already on record: {other.admission_no} {other.full_name}.")


async def _family_for(db: AsyncSession, fv: dict) -> tuple[Family, bool]:
    f = (await db.execute(select(Family).where(Family.guardian_cnic == fv["guardian_cnic"]))).scalar_one_or_none()
    if f is None:
        f = Family(**fv)
        db.add(f)
        await db.flush()
        return f, True
    for k, v in fv.items():
        if v or k in ("guardian_name",):
            setattr(f, k, v)
    return f, False


async def _parent_sign_in(db: AsyncSession, f: Family) -> dict | None:
    """The family's parent sign-in, made with the first child (username = the mobile number)."""
    if f.parent_user_id is not None:
        return None
    name = f.guardian_name if f.guardian_relation != "Father" and f.guardian_name else f.father_name
    user, pw = await sv.sign_in_for(db, f.mobile, name, Role.PARENT)
    f.parent_user_id = user.id
    return {"username": user.username, "password": pw, "who": name}


@router.post("", status_code=201, summary="Admit a student: admission number, family (by CNIC), roll number, sign-ins")
async def admit(body: AdmitIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    sec, sess, cls = await _section(db, user, body.section_id)
    v = _check_student(body.student, first_class=cls.id == await _first_class_id(db))
    fv = _check_family(body.family)
    return await admit_checked(db, user, request, sec, sess, cls, v, fv, admitted_on=body.admitted_on, over_capacity=body.over_capacity)


async def admit_checked(db: AsyncSession, user: User, request: Request, sec: Section, sess: Session, cls: SchoolClass, v: dict, fv: dict, *,
                        admitted_on: date | None, over_capacity: bool, note: str = "") -> dict:
    """Admit a student whose details were checked: used by the admission form and by admissions (Phase 1b)."""
    await _b_form_free(db, v["b_form"])
    full = await _full(db, sec)
    if full and not over_capacity:
        raise Conflict(full + " Admit anyway?", details={"section_full": True})
    family, new_family = await _family_for(db, fv)
    adm_no, serial = await sv.next_admission_no(db, sess.starts_on.year)
    g0 = await db.get(ClassGroup, sec.group_id) if sec.group_id else None
    st = Student(**v, admission_no=adm_no, admission_year=sess.starts_on.year, admission_serial=serial, admitted_on=admitted_on or today(),
                 admitted_class=cls.name + (" " + g0.name if g0 else ""),
                 family_id=family.id, campus_id=sec.campus_id, section_id=sec.id, roll_no=await sv.next_roll(db, sec.id), status=Status.ACTIVE)
    db.add(st)
    await db.flush()
    parent = await _parent_sign_in(db, family)
    student_login = None
    school = await db.get(School, 1)
    if school and school.students_sign_in:
        su, pw = await sv.sign_in_for(db, adm_no, st.full_name, Role.STUDENT)
        st.user_id = su.id
        student_login = {"username": su.username, "password": pw, "who": st.full_name}
    g = await db.get(ClassGroup, sec.group_id) if sec.group_id else None
    await record(db, "students.admit", actor=user, entity_type="student", entity_id=str(st.id),
                 summary=f"Admitted {adm_no} {st.full_name} to {_label(cls, g, sec)}" + (" (over the section's capacity)" if full else "")
                 + ("" if new_family else f", family of {family.father_name}") + note, request=request)
    return {"id": str(st.id), "admission_no": adm_no, "roll_no": st.roll_no, "section": _label(cls, g, sec), "new_family": new_family,
            "siblings": [a + " " + n for a, n in (await db.execute(select(Student.admission_no, Student.full_name)
                                                                    .where(Student.family_id == family.id, Student.id != st.id))).all()],
            "parent_sign_in": parent, "student_sign_in": student_login}


# ------------------------------------------------------------------ find
@router.get("", summary="Students, newest first: search by name, admission no., B-Form, father's CNIC or mobile")
async def list_students(q: str = "", campus_id: uuid.UUID | None = None, class_id: uuid.UUID | None = None, section_id: uuid.UUID | None = None,
                        status: str = Status.ACTIVE, no_photo: bool = False, page: int = 1, size: int = 50, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    size = max(1, min(size, 200))
    query = (select(Student, Family, Section, SchoolClass, ClassGroup, Campus).join(Family, Family.id == Student.family_id)
             .join(Campus, Campus.id == Student.campus_id).outerjoin(Section, Section.id == Student.section_id)
             .outerjoin(SchoolClass, SchoolClass.id == Section.class_id).outerjoin(ClassGroup, ClassGroup.id == Section.group_id))
    scope = sv.campus_scope(user)
    if scope is not None:
        query = query.where(Student.campus_id.in_(scope or {uuid.UUID(int=0)}))
    if status in Status.ALL:
        query = query.where(Student.status == status)
    if no_photo:
        query = query.where(Student.photo == "")
    if campus_id:
        query = query.where(Student.campus_id == campus_id)
    if class_id:
        query = query.where(Section.class_id == class_id)
    if section_id:
        query = query.where(Student.section_id == section_id)
    term = sv.clean(q)
    if term:
        like = f"%{term}%"
        digits = "".join(ch for ch in term if ch.isdigit())
        conds: list = [Student.full_name.ilike(like), Student.admission_no.ilike(like), Family.father_name.ilike(like)]
        if len(digits) >= 4:
            conds += [func.replace(Student.b_form, "-", "").contains(digits), func.replace(Family.guardian_cnic, "-", "").contains(digits),
                      Family.mobile.contains(digits[-10:])]
        query = query.where(or_(*conds))
    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    order = [SchoolClass.position, ClassGroup.position, Section.letter, Student.roll_no] if section_id or class_id \
        else [Student.created_at.desc(), Student.admission_serial.desc().nulls_last(), Student.admission_no.desc()]
    rows = (await db.execute(query.order_by(*order).offset((max(page, 1) - 1) * size).limit(size))).all()
    return {"total": total, "page": page, "size": size,
            "items": [{"id": str(s.id), "admission_no": s.admission_no, "full_name": s.full_name, "gender": s.gender, "father_name": f.father_name,
                       "mobile": f.mobile, "section": _label(c, g, sec) if sec and c else None, "campus": cp.name, "roll_no": s.roll_no,
                       "status": s.status, "has_photo": bool(s.photo)} for s, f, sec, c, g, cp in rows]}


# ------------------------------------------------------------------ one student
async def _student(db: AsyncSession, user: User, student_id: uuid.UUID) -> Student:
    s = await db.get(Student, student_id)
    if s is None or not sv.in_scope(user, s.campus_id):
        raise NotFound("That student is not there (or is on a campus you do not look after).")
    return s


@router.get("/{student_id}", summary="One student with their family and brothers and sisters")
async def get_student(student_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    s = await _student(db, user, student_id)
    sec = await db.get(Section, s.section_id) if s.section_id else None
    cls = await db.get(SchoolClass, sec.class_id) if sec else None
    g = await db.get(ClassGroup, sec.group_id) if sec and sec.group_id else None
    cp = await db.get(Campus, s.campus_id)
    su = await db.get(User, s.user_id) if s.user_id else None
    pu = await db.get(User, s.family.parent_user_id) if s.family.parent_user_id else None
    return {"id": str(s.id), **{k: getattr(s, k) for k in ("admission_no", "full_name", "gender", "b_form", "religion", "nationality", "blood_group",
                                                          "medical_notes", "previous_school", "previous_class", "previous_result", "status", "roll_no")},
            "date_of_birth": s.date_of_birth.isoformat(), "admitted_on": s.admitted_on.isoformat(), "has_photo": bool(s.photo),
            "left_on": s.left_on.isoformat() if s.left_on else None, "leaving_reason": s.leaving_reason,
            "section_id": str(s.section_id) if s.section_id else None, "section": _label(cls, g, sec) if sec and cls else None,
            "class_id": str(cls.id) if cls else None, "campus": cp.name if cp else "",
            "family": await _family_out(db, s.family), "student_sign_in": su.username if su else None, "parent_username": pu.username if pu else None,
            "first_class": bool(cls and cls.id == await _first_class_id(db))}


class StudentPatch(StudentIn):
    photo: str = Field(default="", max_length=80)        # empty = keep the photo


class ChangeIn(BaseModel):
    student: StudentPatch
    family: FamilyIn
    section_id: uuid.UUID
    over_capacity: bool = False


@router.put("/{student_id}", summary="Change a student's record, family details or section (a new section gives the next roll number)")
async def change(student_id: uuid.UUID, body: ChangeIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    s = await _student(db, user, student_id)
    if s.status != Status.ACTIVE:
        raise ValidationFailed("Only the record of a student who is studying can be changed.")
    sec, _, cls = await _section(db, user, body.section_id)
    if not body.student.photo:
        body.student.photo = s.photo
    # the previous school and photo were asked for at admission (an uploaded student may still be without a photo)
    v = _check_student(body.student, first_class=True, photo_needed=bool(s.photo))
    fv = _check_family(body.family)
    await _b_form_free(db, v["b_form"], exclude=s.id)
    changes: list[str] = []
    for k, val in v.items():
        if getattr(s, k) != val:
            changes.append(k.replace("_", " "))
            setattr(s, k, val)
    old_family = s.family
    if fv["guardian_cnic"] != old_family.guardian_cnic:                       # a CNIC typed wrongly, or the child belongs to another family
        fam, _ = await _family_for(db, fv)
        s.family_id = fam.id
        await db.flush()
        await db.refresh(s, ["family"])
        changes.append(f"family (now {fam.father_name}, {fam.guardian_cnic})")
        if not (await db.execute(select(Student.id).where(Student.family_id == old_family.id).limit(1))).first():
            await db.delete(old_family)
        await _parent_sign_in(db, fam)
    else:
        for k, val in fv.items():
            if getattr(old_family, k) != val:
                changes.append(k.replace("_", " "))
                setattr(old_family, k, val)
    if sec.id != s.section_id:
        full = await _full(db, sec, exclude=s.id)
        if full and not body.over_capacity:
            raise Conflict(full + " Move the student anyway?", details={"section_full": True})
        g = await db.get(ClassGroup, sec.group_id) if sec.group_id else None
        s.section_id, s.campus_id, s.roll_no = sec.id, sec.campus_id, None
        await db.flush()
        s.roll_no = await sv.next_roll(db, sec.id)
        changes.append(f"section (now {_label(cls, g, sec)}, roll no. {s.roll_no})")
    if changes:
        await record(db, "students.change", actor=user, entity_type="student", entity_id=str(s.id),
                     summary=f"{s.admission_no} {s.full_name}: changed " + ", ".join(changes), request=request)
    return {"ok": True, "changed": changes}


class SignInIn(BaseModel):
    who: str = Field(pattern="^(parent|student)$")


@router.post("/{student_id}/sign-in", summary="Make the parent's or student's sign-in, or give it a new first password")
async def sign_in(student_id: uuid.UUID, body: SignInIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    s = await _student(db, user, student_id)
    if body.who == "parent":
        f = s.family
        made = await _parent_sign_in(db, f)
        target = await db.get(User, f.parent_user_id)
        label = f"parent of {s.full_name}"
    else:
        school = await db.get(School, 1)
        if not (school and school.students_sign_in):
            raise ValidationFailed("Students do not sign in at this school (School setup → The school).")
        made = None
        if s.user_id is None:
            su, pw = await sv.sign_in_for(db, s.admission_no, s.full_name, Role.STUDENT)
            s.user_id = su.id
            made = {"username": su.username, "password": pw, "who": s.full_name}
        target = await db.get(User, s.user_id)
        label = s.full_name
    assert target is not None
    if made is None or made["password"] is None:
        if any(r in target.role_codes for r in (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.ACCOUNTS, Role.TEACHER)):
            raise NotAllowed("This sign-in belongs to a member of staff: its password is changed by them or a school admin.")
        made = {"username": target.username, "password": await sv.new_password(db, target), "who": target.full_name}
    await record(db, "students.sign_in", actor=user, entity_type="user", entity_id=str(target.id),
                 summary=f"First password given for the sign-in of the {label} ({target.username})", request=request)
    return made


class RenumberIn(BaseModel):
    order: str = Field(pattern="^(name|admission)$")


@router.post("/sections/{section_id}/renumber", summary="Give a section's roll numbers again from 1, by name or by admission")
async def renumber(section_id: uuid.UUID, body: RenumberIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    sec, _, cls = await _section(db, user, section_id)
    order = [Student.full_name, Student.admission_no] if body.order == "name" else [Student.admitted_on, Student.admission_year, Student.admission_serial, Student.admission_no]
    kids = (await db.execute(select(Student).where(Student.section_id == sec.id, Student.status == Status.ACTIVE).order_by(*order))).scalars().all()
    for k in kids:                                  # out of the way first: (section, roll) is unique
        k.roll_no = None
    await db.flush()
    for i, k in enumerate(kids, 1):
        k.roll_no = i
    g = await db.get(ClassGroup, sec.group_id) if sec.group_id else None
    await record(db, "students.renumber", actor=user, entity_type="section", entity_id=str(sec.id),
                 summary=f"Roll numbers of {_label(cls, g, sec)} given again by {'name' if body.order == 'name' else 'admission'} ({len(kids)} students)",
                 request=request)
    return {"ok": True, "students": len(kids)}
