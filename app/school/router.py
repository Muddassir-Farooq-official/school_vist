"""School setup for school admins (Phase 0c): the school, campuses, sessions, the class ladder, groups, subjects and
sections. Every change is in the audit log."""
from __future__ import annotations

import re
import uuid
from datetime import date

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth.models import Role, User
from app.core.db import get_db
from app.core.deps import require
from app.core.errors import Conflict, NotFound, ValidationFailed
from pathlib import Path

from app.core.config import settings
from app.web import brand
from app.school.models import STAGES, SUGGESTED_GROUPS, Campus, ClassGroup, School, SchoolClass, Section, Session, Subject

router = APIRouter(prefix="/api/v1/setup", tags=["school setup"])
admin = require(Role.ADMIN)
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def clean(v: str) -> str:
    return " ".join((v or "").split())


# ------------------------------------------------------------------ reading
def _class_out(c: SchoolClass, groups: list[ClassGroup], subjects: list[Subject]) -> dict:
    return {"id": str(c.id), "name": c.name, "stage": c.stage, "stage_label": STAGES.get(c.stage, c.stage), "position": c.position,
            "next_class_id": str(c.next_class_id) if c.next_class_id else None,
            "groups": [{"id": str(g.id), "name": g.name} for g in groups],
            "subjects": [{"id": str(s.id), "name": s.name, "group_id": str(s.group_id) if s.group_id else None, "total_marks": s.total_marks,
                          "pass_marks": s.pass_marks, "practical_marks": s.practical_marks} for s in subjects]}


async def _current(db: AsyncSession) -> Session | None:
    return (await db.execute(select(Session).where(Session.is_current))).scalar_one_or_none()


@router.get("", summary="Everything on the setup page, with what is still missing")
async def overview(session_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    school = await db.get(School, 1)
    campuses = (await db.execute(select(Campus).order_by(Campus.position, Campus.name))).scalars().all()
    sessions = (await db.execute(select(Session).order_by(Session.starts_on.desc()))).scalars().all()
    classes = (await db.execute(select(SchoolClass).order_by(SchoolClass.position, SchoolClass.name))).scalars().all()
    groups = (await db.execute(select(ClassGroup).order_by(ClassGroup.position, ClassGroup.name))).scalars().all()
    subjects = (await db.execute(select(Subject).order_by(Subject.position, Subject.name))).scalars().all()
    cur = next((s for s in sessions if s.is_current), None)
    shown = next((s for s in sessions if s.id == session_id), cur)
    sections = (await db.execute(select(Section).where(Section.session_id == shown.id))).scalars().all() if shown else []
    out_classes = [_class_out(c, [g for g in groups if g.class_id == c.id], [s for s in subjects if s.class_id == c.id]) for c in classes]
    gaps: list[tuple[str, str]] = []
    if school is None or not school.name:
        gaps.append(("school", "the school's name"))
    if not campuses:
        gaps.append(("campus", "at least one campus"))
    if cur is None:
        gaps.append(("session", "the current session"))
    if not classes:
        gaps.append(("classes", "the classes"))
    no_subjects = [c["name"] for c in out_classes if not c["subjects"]]
    if no_subjects:
        gaps.append(("subjects", "subjects for " + ", ".join(no_subjects[:4]) + (" and more" if len(no_subjects) > 4 else "")))
    has_sections = bool(sections) if shown == cur else bool(cur and (await db.execute(select(Section.id).where(Section.session_id == cur.id).limit(1))).first())
    if cur and classes and not has_sections:
        gaps.append(("sections", "sections for the current session"))
    missing = [text for _, text in gaps]
    return {
        "school": None if school is None else {k: getattr(school, k) for k in ("name", "short_name", "registration_no", "board", "address", "city",
                                                                              "phone", "email", "website", "principal_name", "students_sign_in", "logo", "brand_color")}
        | {"colour": brand.chosen_colour(school)[0], "colour_from": brand.chosen_colour(school)[1],
           "logo_colour": brand.logo_colour(Path(settings.storage_local_path) / "branding" / school.logo) if school.logo else None},
        "campuses": [{"id": str(c.id), "name": c.name, "address": c.address, "phone": c.phone, "is_active": c.is_active} for c in campuses],
        "sessions": [{"id": str(s.id), "name": s.name, "starts_on": s.starts_on.isoformat(), "ends_on": s.ends_on.isoformat(), "is_current": s.is_current}
                     for s in sessions],
        "classes": out_classes,
        "sections_session_id": str(shown.id) if shown else None,
        "sections": [{"id": str(x.id), "campus_id": str(x.campus_id), "class_id": str(x.class_id), "group_id": str(x.group_id) if x.group_id else None,
                      "letter": x.letter, "capacity": x.capacity, "room": x.room} for x in sections],
        "stages": [{"code": k, "label": v} for k, v in STAGES.items()],
        "suggested_groups": SUGGESTED_GROUPS,
        "missing": missing,
        "missing_keys": [k for k, _ in gaps],
    }


# ------------------------------------------------------------------ the school
class SchoolIn(BaseModel):
    name: str = Field(min_length=3, max_length=150)
    short_name: str = Field(default="", max_length=40)
    registration_no: str = Field(default="", max_length=80)
    board: str = Field(default="", max_length=120)
    address: str = Field(default="", max_length=250)
    city: str = Field(default="", max_length=80)
    phone: str = Field(default="", max_length=40)
    email: str = Field(default="", max_length=120)
    website: str = Field(default="", max_length=120)
    principal_name: str = Field(default="", max_length=120)
    students_sign_in: bool = False
    brand_color: str = Field(default="", pattern=r"^(#[0-9a-fA-F]{6})?$")      # empty = use the logo's colour


@router.put("/school", summary="The school's name and details (printed on letters, vouchers and report cards later)")
async def save_school(body: SchoolIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    s = await db.get(School, 1)
    if s is None:
        s = School(id=1, name=clean(body.name))
        db.add(s)
    for k, v in body.model_dump().items():
        setattr(s, k, clean(v) if isinstance(v, str) else v)
    from app.web import brand

    brand.forget()
    if s.email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", s.email):
        raise ValidationFailed("The email address does not look right.")
    await record(db, "setup.school", actor=user, entity_type="school", entity_id="1", summary=f"School details saved: {s.name}", request=request)
    return {"ok": True}


# ------------------------------------------------------------------ campuses
class CampusIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    address: str = Field(default="", max_length=250)
    phone: str = Field(default="", max_length=40)
    is_active: bool = True


async def _unique(db, model, name: str, *, exclude: uuid.UUID | None = None, what: str, **where) -> None:
    q = select(model).where(func.lower(model.name) == name.lower(), *[getattr(model, k) == v for k, v in where.items()])
    if exclude:
        q = q.where(model.id != exclude)
    if (await db.execute(q)).first():
        raise Conflict(f"There is already {what} called {name}.")


@router.post("/campuses", status_code=201, summary="Add a campus")
async def add_campus(body: CampusIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    name = clean(body.name)
    await _unique(db, Campus, name, what="a campus")
    n = (await db.execute(select(func.count()).select_from(Campus))).scalar_one()
    c = Campus(name=name, address=clean(body.address), phone=clean(body.phone), is_active=body.is_active, position=n)
    db.add(c)
    await db.flush()
    await record(db, "setup.campus", actor=user, entity_type="campus", entity_id=str(c.id), summary=f"Campus added: {name}", request=request)
    return {"id": str(c.id)}


@router.patch("/campuses/{campus_id}", summary="Change a campus")
async def edit_campus(campus_id: uuid.UUID, body: CampusIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    c = await db.get(Campus, campus_id) or _missing("campus")
    name = clean(body.name)
    await _unique(db, Campus, name, exclude=c.id, what="a campus")
    c.name, c.address, c.phone, c.is_active = name, clean(body.address), clean(body.phone), body.is_active
    await record(db, "setup.campus", actor=user, entity_type="campus", entity_id=str(c.id), summary=f"Campus changed: {name}", request=request)
    return {"ok": True}


@router.delete("/campuses/{campus_id}", status_code=204, summary="Remove a campus that has no sections")
async def remove_campus(campus_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> None:
    c = await db.get(Campus, campus_id) or _missing("campus")
    if (await db.execute(select(Section.id).where(Section.campus_id == c.id).limit(1))).first():
        raise Conflict(f"{c.name} has sections. Remove its sections first, or mark the campus as closed.")
    await record(db, "setup.campus", actor=user, entity_type="campus", entity_id=str(c.id), summary=f"Campus removed: {c.name}", request=request)
    await db.delete(c)


def _missing(what: str):
    raise NotFound(f"That {what} was not found. Reload the page.")


# ------------------------------------------------------------------ sessions
class SessionIn(BaseModel):
    name: str = Field(default="", max_length=20)
    starts_on: date
    ends_on: date


async def _check_session(db, body: SessionIn, exclude: uuid.UUID | None = None) -> str:
    if body.ends_on <= body.starts_on:
        raise ValidationFailed("The session must end after it starts.")
    if (body.ends_on - body.starts_on).days > 500:
        raise ValidationFailed("A session is one school year: at most about 16 months.")
    name = clean(body.name) or (f"{body.starts_on.year}-{str(body.ends_on.year)[2:]}" if body.ends_on.year != body.starts_on.year else str(body.starts_on.year))
    q = select(Session).where(Session.starts_on <= body.ends_on, Session.ends_on >= body.starts_on)
    if exclude:
        q = q.where(Session.id != exclude)
    other = (await db.execute(q)).scalars().first()
    if other:
        raise Conflict(f"These dates overlap the session {other.name} ({other.starts_on:%d %b %Y} to {other.ends_on:%d %b %Y}).")
    await _unique(db, Session, name, exclude=exclude, what="a session")
    return name


@router.post("/sessions", status_code=201, summary="Add a session with the school's own dates (the first one becomes current)")
async def add_session(body: SessionIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    name = await _check_session(db, body)
    first = (await _current(db)) is None
    s = Session(name=name, starts_on=body.starts_on, ends_on=body.ends_on, is_current=first)
    db.add(s)
    await db.flush()
    await record(db, "setup.session", actor=user, entity_type="session", entity_id=str(s.id),
                 summary=f"Session added: {name} ({body.starts_on:%d %b %Y} to {body.ends_on:%d %b %Y})" + (", current" if first else ""), request=request)
    return {"id": str(s.id), "name": name}


@router.patch("/sessions/{session_id}", summary="Change a session's name or dates")
async def edit_session(session_id: uuid.UUID, body: SessionIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    s = await db.get(Session, session_id) or _missing("session")
    s.name = await _check_session(db, body, exclude=s.id)
    s.starts_on, s.ends_on = body.starts_on, body.ends_on
    await record(db, "setup.session", actor=user, entity_type="session", entity_id=str(s.id), summary=f"Session changed: {s.name}", request=request)
    return {"ok": True}


@router.post("/sessions/{session_id}/current", summary="Make this the current session")
async def make_current(session_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    s = await db.get(Session, session_id) or _missing("session")
    await db.execute(update(Session).where(Session.is_current).values(is_current=False))
    await db.flush()
    s.is_current = True
    await record(db, "setup.session", actor=user, entity_type="session", entity_id=str(s.id), summary=f"Current session is now {s.name}", request=request)
    return {"ok": True}


class CopyIn(BaseModel):
    from_session_id: uuid.UUID


@router.post("/sessions/{session_id}/copy-sections", summary="Give a new session the same sections as an earlier one")
async def copy_sections(session_id: uuid.UUID, body: CopyIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    to = await db.get(Session, session_id) or _missing("session")
    src = await db.get(Session, body.from_session_id) or _missing("session")
    have = {(x.campus_id, x.class_id, x.group_id, x.letter) for x in (await db.execute(select(Section).where(Section.session_id == to.id))).scalars()}
    made = 0
    for x in (await db.execute(select(Section).where(Section.session_id == src.id))).scalars().all():
        if (x.campus_id, x.class_id, x.group_id, x.letter) not in have:
            db.add(Section(session_id=to.id, campus_id=x.campus_id, class_id=x.class_id, group_id=x.group_id, letter=x.letter, capacity=x.capacity, room=x.room))
            made += 1
    await record(db, "setup.sections", actor=user, entity_type="session", entity_id=str(to.id), summary=f"{made} sections copied from {src.name} to {to.name}",
                 request=request)
    return {"copied": made}


# ------------------------------------------------------------------ classes
class ClassIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    stage: str = Field(max_length=10)
    next_class_id: uuid.UUID | None = None
    leaves_school: bool = False                 # no next class: students finish school after this one


async def _check_ladder(db, cls: SchoolClass) -> None:
    seen, cur = {cls.id}, cls.next_class_id
    while cur:
        if cur in seen:
            raise ValidationFailed("That next class makes a loop: students would come back to the same class.")
        seen.add(cur)
        cur = (await db.execute(select(SchoolClass.next_class_id).where(SchoolClass.id == cur))).scalar_one_or_none()


@router.post("/classes", status_code=201, summary="Add a class at the end of the ladder (the class before it moves up to it)")
async def add_class(body: ClassIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    if body.stage not in STAGES:
        raise ValidationFailed("Choose what kind of class it is.")
    name = clean(body.name)
    await _unique(db, SchoolClass, name, what="a class")
    last = (await db.execute(select(SchoolClass).order_by(SchoolClass.position.desc()).limit(1))).scalar_one_or_none()
    c = SchoolClass(name=name, stage=body.stage, position=(last.position + 1) if last else 0)
    db.add(c)
    await db.flush()
    if last is not None and last.next_class_id is None:
        last.next_class_id = c.id                                  # the ladder continues to the new class
    for i, g in enumerate(SUGGESTED_GROUPS.get(body.stage, [])):
        db.add(ClassGroup(class_id=c.id, name=g, position=i))
    await record(db, "setup.class", actor=user, entity_type="class", entity_id=str(c.id), summary=f"Class added: {name}", request=request)
    return {"id": str(c.id)}


@router.patch("/classes/{class_id}", summary="Rename a class, change its kind or the class it moves up to")
async def edit_class(class_id: uuid.UUID, body: ClassIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    c = await db.get(SchoolClass, class_id) or _missing("class")
    if body.stage not in STAGES:
        raise ValidationFailed("Choose what kind of class it is.")
    name = clean(body.name)
    await _unique(db, SchoolClass, name, exclude=c.id, what="a class")
    if body.next_class_id == c.id:
        raise ValidationFailed("A class can't move up to itself.")
    if body.next_class_id and not await db.get(SchoolClass, body.next_class_id):
        _missing("class")
    c.name, c.stage = name, body.stage
    c.next_class_id = None if body.leaves_school else body.next_class_id
    await _check_ladder(db, c)
    await record(db, "setup.class", actor=user, entity_type="class", entity_id=str(c.id), summary=f"Class changed: {name}", request=request)
    return {"ok": True}


class OrderIn(BaseModel):
    class_ids: list[uuid.UUID] = Field(min_length=1, max_length=40)


@router.put("/classes/order", summary="Put the classes in order; each moves up to the next (the last one leaves school)")
async def order_classes(body: OrderIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    classes = {c.id: c for c in (await db.execute(select(SchoolClass))).scalars()}
    if set(body.class_ids) != set(classes) or len(body.class_ids) != len(classes):
        raise ValidationFailed("Give every class exactly once.")
    for i, cid in enumerate(body.class_ids):
        classes[cid].position = i
        classes[cid].next_class_id = body.class_ids[i + 1] if i + 1 < len(body.class_ids) else None
    await record(db, "setup.class", actor=user, entity_type="class", summary="Class order changed: " + " > ".join(classes[c].name for c in body.class_ids),
                 request=request)
    return {"ok": True}


@router.delete("/classes/{class_id}", status_code=204, summary="Remove a class that has no sections")
async def remove_class(class_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> None:
    c = await db.get(SchoolClass, class_id) or _missing("class")
    if (await db.execute(select(Section.id).where(Section.class_id == c.id).limit(1))).first():
        raise Conflict(f"{c.name} has sections. Remove them first.")
    before = (await db.execute(select(SchoolClass).where(SchoolClass.next_class_id == c.id))).scalars().all()
    for b in before:
        b.next_class_id = c.next_class_id                         # the ladder closes the gap
    await record(db, "setup.class", actor=user, entity_type="class", entity_id=str(c.id), summary=f"Class removed: {c.name}", request=request)
    await db.delete(c)


# ------------------------------------------------------------------ groups
class GroupIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)


@router.post("/classes/{class_id}/groups", status_code=201, summary="Add a group (Science, Arts, Pre-Medical ...) to a class")
async def add_group(class_id: uuid.UUID, body: GroupIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    c = await db.get(SchoolClass, class_id) or _missing("class")
    name = clean(body.name)
    await _unique(db, ClassGroup, name, what=f"a group in {c.name}", class_id=c.id)
    n = (await db.execute(select(func.count()).select_from(ClassGroup).where(ClassGroup.class_id == c.id))).scalar_one()
    g = ClassGroup(class_id=c.id, name=name, position=n)
    db.add(g)
    await db.flush()
    await record(db, "setup.group", actor=user, entity_type="class", entity_id=str(c.id), summary=f"Group added to {c.name}: {name}", request=request)
    return {"id": str(g.id)}


@router.patch("/groups/{group_id}", summary="Rename a group")
async def rename_group(group_id: uuid.UUID, body: GroupIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    g = await db.get(ClassGroup, group_id) or _missing("group")
    name = clean(body.name)
    await _unique(db, ClassGroup, name, exclude=g.id, what="a group in this class", class_id=g.class_id)
    old, g.name = g.name, name
    await record(db, "setup.group", actor=user, entity_type="group", entity_id=str(g.id), summary=f"Group renamed: {old} to {name}", request=request)
    return {"ok": True}


@router.delete("/groups/{group_id}", status_code=204, summary="Remove a group that has no sections (its own subjects go with it)")
async def remove_group(group_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> None:
    g = await db.get(ClassGroup, group_id) or _missing("group")
    if (await db.execute(select(Section.id).where(Section.group_id == g.id).limit(1))).first():
        raise Conflict(f"The {g.name} group has sections. Remove them first.")
    await record(db, "setup.group", actor=user, entity_type="group", entity_id=str(g.id), summary=f"Group removed: {g.name}", request=request)
    await db.delete(g)


# ------------------------------------------------------------------ subjects
class SubjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    group_id: uuid.UUID | None = None               # empty = every group of the class
    total_marks: int = Field(default=100, ge=1, le=1000)
    pass_marks: int = Field(default=33, ge=0, le=1000)
    practical_marks: int = Field(default=0, ge=0, le=1000)


def _check_marks(b: SubjectIn) -> None:
    if b.pass_marks > b.total_marks:
        raise ValidationFailed(f"{b.name}: the pass marks ({b.pass_marks}) are more than the total ({b.total_marks}).")
    if b.practical_marks >= b.total_marks:
        raise ValidationFailed(f"{b.name}: the practical part must be less than the total; the rest is theory.")


async def _check_group(db, class_id: uuid.UUID, group_id: uuid.UUID | None) -> None:
    if group_id:
        g = await db.get(ClassGroup, group_id)
        if g is None or g.class_id != class_id:
            raise ValidationFailed("That group is not part of this class.")


@router.post("/classes/{class_id}/subjects", status_code=201, summary="Add a subject to a class (or one group of it)")
async def add_subject(class_id: uuid.UUID, body: SubjectIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    c = await db.get(SchoolClass, class_id) or _missing("class")
    _check_marks(body)
    await _check_group(db, c.id, body.group_id)
    name = clean(body.name)
    await _unique(db, Subject, name, what=f"a subject in {c.name}" + (" for this group" if body.group_id else ""), class_id=c.id, group_id=body.group_id)
    n = (await db.execute(select(func.count()).select_from(Subject).where(Subject.class_id == c.id))).scalar_one()
    s = Subject(class_id=c.id, group_id=body.group_id, name=name, total_marks=body.total_marks, pass_marks=body.pass_marks,
                practical_marks=body.practical_marks, position=n)
    db.add(s)
    await db.flush()
    await record(db, "setup.subject", actor=user, entity_type="class", entity_id=str(c.id), summary=f"Subject added to {c.name}: {name} ({body.total_marks}, pass {body.pass_marks})",
                 request=request)
    return {"id": str(s.id)}


@router.patch("/subjects/{subject_id}", summary="Change a subject's name or marks")
async def edit_subject(subject_id: uuid.UUID, body: SubjectIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    s = await db.get(Subject, subject_id) or _missing("subject")
    _check_marks(body)
    await _check_group(db, s.class_id, body.group_id)
    name = clean(body.name)
    await _unique(db, Subject, name, exclude=s.id, what="a subject with that name here", class_id=s.class_id, group_id=body.group_id)
    s.name, s.group_id, s.total_marks, s.pass_marks, s.practical_marks = name, body.group_id, body.total_marks, body.pass_marks, body.practical_marks
    await record(db, "setup.subject", actor=user, entity_type="subject", entity_id=str(s.id), summary=f"Subject changed: {name}", request=request)
    return {"ok": True}


@router.delete("/subjects/{subject_id}", status_code=204, summary="Remove a subject")
async def remove_subject(subject_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> None:
    s = await db.get(Subject, subject_id) or _missing("subject")
    await record(db, "setup.subject", actor=user, entity_type="subject", entity_id=str(s.id), summary=f"Subject removed: {s.name}", request=request)
    await db.delete(s)


# ------------------------------------------------------------------ sections
class SectionsIn(BaseModel):
    session_id: uuid.UUID
    campus_id: uuid.UUID
    class_id: uuid.UUID
    group_id: uuid.UUID | None = None
    count: int = Field(ge=0, le=26)                  # A, B, C ...: this many sections


@router.put("/sections", summary="How many sections a class (or group) has at a campus this session: A, B, C ...")
async def set_sections(body: SectionsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    session = await db.get(Session, body.session_id) or _missing("session")
    campus = await db.get(Campus, body.campus_id) or _missing("campus")
    cls = await db.get(SchoolClass, body.class_id) or _missing("class")
    await _check_group(db, cls.id, body.group_id)
    where = (Section.session_id == session.id, Section.campus_id == campus.id, Section.class_id == cls.id,
             Section.group_id.is_(None) if body.group_id is None else Section.group_id == body.group_id)
    have = {x.letter for x in (await db.execute(select(Section).where(*where))).scalars()}
    want = set(LETTERS[:body.count])
    for letter in sorted(want - have):
        db.add(Section(session_id=session.id, campus_id=campus.id, class_id=cls.id, group_id=body.group_id, letter=letter))
    gone = have - want
    if gone:
        # Phase 1 will refuse to remove a section that has students; in Phase 0c no section has any yet.
        await db.execute(delete(Section).where(*where, Section.letter.in_(gone)))
    await record(db, "setup.sections", actor=user, entity_type="class", entity_id=str(cls.id),
                 summary=f"{cls.name} at {campus.name}, {session.name}: {body.count} section(s)" + (f" ({', '.join(sorted(want))})" if want else ""),
                 request=request)
    return {"letters": sorted(want)}


class SectionEditIn(BaseModel):
    capacity: int | None = Field(default=None, ge=1, le=200)
    room: str = Field(default="", max_length=40)


@router.patch("/sections/{section_id}", summary="A section's room and how many students it can take")
async def edit_section(section_id: uuid.UUID, body: SectionEditIn, request: Request, db: AsyncSession = Depends(get_db),
                       user: User = Depends(admin)) -> dict:
    x = await db.get(Section, section_id) or _missing("section")
    x.capacity, x.room = body.capacity, clean(body.room)
    await record(db, "setup.sections", actor=user, entity_type="section", entity_id=str(x.id),
                 summary=f"Section {x.letter}: room {x.room or 'none'}, places {x.capacity or 'any'}", request=request)
    return {"ok": True}


# ------------------------------------------------------------------ the school's name and address, for printing (any member of staff)
info = APIRouter(prefix="/api/v1/school", tags=["setup"])


@info.get("", summary="The school's name, address and contact details (printed on slips, letters and vouchers)")
async def school_info(db: AsyncSession = Depends(get_db), user: User = Depends(require(Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.ACCOUNTS, Role.TEACHER))) -> dict:
    s = await db.get(School, 1)
    return {k: getattr(s, k) if s else "" for k in ("name", "short_name", "address", "city", "phone", "email", "website", "board", "logo")}
