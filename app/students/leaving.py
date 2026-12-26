"""Leaving the school, being struck off, coming back, and certificates (Phase 1d). Owner's decisions (December 2026):
- staff mark a student as left or struck off by hand, with the date and reason (automatic rules may come with attendance
  and fees); admins, the principal, accounts and campus heads (own campus) may do it
- a student who comes back keeps the same admission number: the record is opened again in a section of the current session
- School Leaving Certificate (SLC-<year>-<n>) and Character Certificate (CC-<year>-<n>), year = the session's start year
- the SLC shows the date of birth in figures and words, the class at admission and at leaving, conduct, the reason for
  leaving and the last exam passed
- a reprint keeps the serial and is marked Duplicate; every print is in the audit log
- each certificate has a QR code opening a public page that confirms it is genuine
- unpaid dues will block the certificate once Fees is built (Phase 2)
"""
from __future__ import annotations

import io
import secrets
import uuid
from datetime import date

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth.models import Role, User
from app.core.config import settings
from app.core.db import get_db
from app.core.deps import require
from app.core.errors import NotFound, ValidationFailed
from app.core.ratelimit import hit
from app.school.models import ClassGroup, School, SchoolClass, Section, Session
from app.students import router as st
from app.students import service as sv
from app.students.models import CONDUCTS, REASONS, CertKind, Certificate, Family, Status, Student

router = APIRouter(tags=["students"])
staff = st.staff
admin = require(Role.ADMIN)


# ------------------------------------------------------------------ dates in words, for the SLC
_ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen",
         "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]
_ORD = {1: "First", 2: "Second", 3: "Third", 4: "Fourth", 5: "Fifth", 6: "Sixth", 7: "Seventh", 8: "Eighth", 9: "Ninth", 10: "Tenth", 11: "Eleventh",
        12: "Twelfth", 13: "Thirteenth", 14: "Fourteenth", 15: "Fifteenth", 16: "Sixteenth", 17: "Seventeenth", 18: "Eighteenth", 19: "Nineteenth",
        20: "Twentieth", 30: "Thirtieth"}
_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def _below_100(n: int) -> str:
    return _ONES[n] if n < 20 else _TENS[n // 10] + ("-" + _ONES[n % 10] if n % 10 else "")


def _year_words(y: int) -> str:
    if 2000 <= y < 2100:
        return "Two Thousand" + (" " + _below_100(y - 2000) if y > 2000 else "")
    return _below_100(y // 100) + " Hundred" + (" " + _below_100(y % 100) if y % 100 else "")


def date_in_words(d: date) -> str:
    """04 May 2017 -> 'Fourth May, Two Thousand Seventeen' (as written on Pakistani certificates)."""
    day = _ORD.get(d.day) or (_TENS[d.day // 10] + "-" + _ORD[d.day % 10])
    return f"{day} {_MONTHS[d.month - 1]}, {_year_words(d.year)}"


def nice(d: date | None) -> str:
    return d.strftime("%d %B %Y").lstrip("0") if d else ""


# ------------------------------------------------------------------ leaving and coming back
class LeaveIn(BaseModel):
    status: str = Field(pattern="^(LEFT|STRUCK_OFF)$")
    on: date
    reason: str = Field(min_length=3, max_length=200)
    conduct: str = Field(default="", max_length=40)
    last_exam: str = Field(default="", max_length=150)


@router.post("/api/v1/students/{student_id}/leave", summary="The student left the school, or is struck off (with the date and reason)")
async def leave(student_id: uuid.UUID, body: LeaveIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    s = await st._student(db, user, student_id)
    if s.status != Status.ACTIVE:
        raise ValidationFailed("This student is not studying here now.")
    if body.on < s.admitted_on or body.on > st.today():
        raise ValidationFailed("The date must be between their admission and today.")
    if body.conduct and body.conduct not in CONDUCTS:
        raise ValidationFailed("Choose the conduct from the list.")
    s.status, s.left_on, s.leaving_reason = body.status, body.on, sv.clean(body.reason)
    s.conduct = body.conduct or s.conduct
    s.last_exam = sv.clean(body.last_exam) or s.last_exam
    await record(db, "students.leave", actor=user, entity_type="student", entity_id=str(s.id),
                 summary=f"{s.admission_no} {s.full_name}: {'left the school' if body.status == Status.LEFT else 'struck off'} on {nice(body.on)} ({s.leaving_reason})",
                 request=request)
    return {"ok": True, "status": s.status}


class ReadmitIn(BaseModel):
    section_id: uuid.UUID
    over_capacity: bool = False


@router.post("/api/v1/students/{student_id}/readmit", summary="A student who left or was struck off comes back: same admission number, a section now")
async def readmit(student_id: uuid.UUID, body: ReadmitIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    s = await st._student(db, user, student_id)
    if s.status == Status.ACTIVE:
        raise ValidationFailed("This student is studying here already.")
    sec, _, cls = await st._section(db, user, body.section_id)
    full = await st._full(db, sec)
    if full and not body.over_capacity:
        from app.core.errors import Conflict

        raise Conflict(full + " Admit anyway?", details={"section_full": True})
    was = Status.LABELS[s.status].lower()
    s.status, s.section_id, s.campus_id, s.roll_no = Status.ACTIVE, sec.id, sec.campus_id, None
    s.left_on, s.leaving_reason = None, ""
    await db.flush()
    s.roll_no = await sv.next_roll(db, sec.id)
    g = await db.get(ClassGroup, sec.group_id) if sec.group_id else None
    await record(db, "students.readmit", actor=user, entity_type="student", entity_id=str(s.id),
                 summary=f"{s.admission_no} {s.full_name} admitted again ({was} before) to {st._label(cls, g, sec)}, roll no. {s.roll_no}", request=request)
    return {"ok": True, "section": st._label(cls, g, sec), "roll_no": s.roll_no}


# ------------------------------------------------------------------ certificates
def _cert_out(c: Certificate) -> dict:
    return {"id": str(c.id), "kind": c.kind, "label": CertKind.LABELS[c.kind], "serial": c.serial, "issued_on": c.issued_on.isoformat(),
            "prints": c.prints}


@router.get("/api/v1/students/{student_id}/certificates", summary="The certificates given to a student, and what the forms need")
async def certificates(student_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    s = await st._student(db, user, student_id)
    rows = (await db.execute(select(Certificate).where(Certificate.student_id == s.id).order_by(Certificate.created_at))).scalars().all()
    return {"items": [_cert_out(c) for c in rows], "conducts": CONDUCTS, "reasons": REASONS, "dues_checked": False,
            "admitted_class": s.admitted_class, "conduct": s.conduct, "last_exam": s.last_exam}


class CertIn(BaseModel):
    kind: str = Field(pattern="^(SLC|CC)$")
    conduct: str = Field(max_length=40)
    last_exam: str = Field(default="", max_length=150)
    admitted_class: str = Field(default="", max_length=80)      # an uploaded student's class at admission (not known before)


async def _class_now(db: AsyncSession, s: Student) -> str:
    sec = await db.get(Section, s.section_id) if s.section_id else None
    cls = await db.get(SchoolClass, sec.class_id) if sec else None
    g = await db.get(ClassGroup, sec.group_id) if sec and sec.group_id else None
    return (cls.name + (" " + g.name if g else "")) if cls else ""


@router.post("/api/v1/students/{student_id}/certificates", status_code=201, summary="Give a School Leaving or Character Certificate (one of each kind)")
async def issue(student_id: uuid.UUID, body: CertIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    s = await st._student(db, user, student_id)
    have = (await db.execute(select(Certificate).where(Certificate.student_id == s.id, Certificate.kind == body.kind))).scalar_one_or_none()
    if have is not None:
        raise ValidationFailed(f"{CertKind.LABELS[body.kind]} {have.serial} was already given: print it again (it is marked Duplicate).")
    if body.conduct not in CONDUCTS:
        raise ValidationFailed("Choose the conduct from the list.")
    if body.kind == CertKind.SLC and s.status != Status.LEFT:
        raise ValidationFailed("The School Leaving Certificate is given once the student has left (mark them as left first).")
    if body.admitted_class:
        s.admitted_class = sv.clean(body.admitted_class)
    if body.kind == CertKind.SLC and not s.admitted_class:
        raise ValidationFailed("Write the class they were admitted to (not known for an uploaded student).")
    s.conduct = body.conduct
    s.last_exam = sv.clean(body.last_exam) or s.last_exam
    if body.kind == CertKind.SLC and not s.last_exam:
        raise ValidationFailed("Write the last exam they passed (e.g. Annual exam 2026, Class 5, 78%; or the board roll no.).")
    cur = (await db.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    year = cur.starts_on.year if cur else st.today().year
    n: int = (await db.execute(text("INSERT INTO certificate_counters (kind, year, last) VALUES (:k, :y, 1) ON CONFLICT (kind, year) DO UPDATE "
                               "SET last = certificate_counters.last + 1 RETURNING last"), {"k": body.kind, "y": year})).scalar_one()
    fam = await db.get(Family, s.family_id)
    now_class = await _class_now(db, s)
    data = {"name": s.full_name, "gender": s.gender, "father_name": fam.father_name if fam else "", "admission_no": s.admission_no,
            "date_of_birth": s.date_of_birth.isoformat(), "date_of_birth_words": date_in_words(s.date_of_birth),
            "admitted_on": s.admitted_on.isoformat(), "admitted_class": s.admitted_class, "class_now": now_class,
            "left_on": s.left_on.isoformat() if s.left_on else None, "reason": s.leaving_reason, "conduct": s.conduct, "last_exam": s.last_exam,
            "status": s.status}
    c = Certificate(kind=body.kind, year=year, number=n, serial=f"{body.kind}-{year}-{n:04d}", student_id=s.id, issued_on=st.today(),
                    issued_by=user.id, data=data, verify_code=secrets.token_urlsafe(12)[:16])
    db.add(c)
    await db.flush()
    await record(db, "certificates.issue", actor=user, entity_type="certificate", entity_id=str(c.id),
                 summary=f"{CertKind.LABELS[c.kind]} {c.serial} given to {s.admission_no} {s.full_name}", request=request)
    return _cert_out(c)


async def _cert(db: AsyncSession, user: User, cert_id: uuid.UUID) -> tuple[Certificate, Student]:
    c = await db.get(Certificate, cert_id)
    s = await db.get(Student, c.student_id) if c else None
    if c is None or s is None or not sv.in_scope(user, s.campus_id):
        raise NotFound("That certificate is not there.")
    return c, s


def verify_url(code: str) -> str:
    return f"{(settings.public_url or '').rstrip('/')}/verify/{code}"


@router.get("/api/v1/certificates/{cert_id}", summary="A certificate to print: what it says, the school, the QR code, original or duplicate")
async def get_cert(cert_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    from app.auth.totp import qr_svg

    c, s = await _cert(db, user, cert_id)
    school = await db.get(School, 1)
    return {**_cert_out(c), "student_id": str(s.id), "data": c.data, "duplicate": c.prints > 0, "verify_url": verify_url(c.verify_code), "qr_svg": qr_svg(verify_url(c.verify_code)),
            "school": {k: getattr(school, k) if school else "" for k in ("name", "address", "city", "phone", "email", "website", "board", "registration_no",
                                                                        "principal_name")},
            "logo": bool(school and school.logo)}


@router.post("/api/v1/certificates/{cert_id}/print", summary="Count a print (the first is the original; later ones are duplicates)")
async def printed(cert_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(staff)) -> dict:
    c, s = await _cert(db, user, cert_id)
    c.prints += 1
    await record(db, "certificates.print", actor=user, entity_type="certificate", entity_id=str(c.id),
                 summary=f"{c.serial} printed{' (duplicate)' if c.prints > 1 else ''} for {s.admission_no} {s.full_name}", request=request)
    return {"duplicate": c.prints > 1, "prints": c.prints}


@router.get("/api/v1/verify/{code}", summary="Is this certificate genuine? (public: opened from the QR code)", tags=["public"])
async def verify(code: str, request: Request, db: AsyncSession = Depends(get_db)) -> dict:
    ip = request.client.host if request.client else "?"
    if not await hit(f"verify:{ip}", 60, 3600):
        raise ValidationFailed("Too many checks from this connection: try again in an hour.")
    c = (await db.execute(select(Certificate).where(Certificate.verify_code == code[:24]))).scalar_one_or_none()
    school = await db.get(School, 1)
    if c is None:
        return {"genuine": False, "school": school.name if school else ""}
    return {"genuine": True, "school": school.name if school else "", "kind": CertKind.LABELS[c.kind], "serial": c.serial,
            "issued_on": nice(c.issued_on), "name": c.data.get("name"), "father_name": c.data.get("father_name"), "admission_no": c.data.get("admission_no"),
            "class": c.data.get("class_now"), "left_on": nice(date.fromisoformat(c.data["left_on"])) if c.data.get("left_on") else None, "logo": bool(school and school.logo)}


# ------------------------------------------------------------------ the school's logo
def _logo_dir():
    from pathlib import Path

    d = Path(settings.storage_local_path) / "branding"
    d.mkdir(parents=True, exist_ok=True)
    return d


@router.post("/api/v1/setup/logo", summary="The school's logo for certificates and slips (PNG or JPEG; made at most 400 px)", tags=["setup"])
async def upload_logo(request: Request, file: UploadFile = File(...), db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    from PIL import Image, UnidentifiedImageError

    data = await file.read(3 * 1024 * 1024 + 1)
    if len(data) > 3 * 1024 * 1024:
        raise ValidationFailed("The logo is too large (at most 3 MB).")
    try:
        raw = Image.open(io.BytesIO(data))
        if raw.format not in ("PNG", "JPEG", "WEBP"):
            raise ValidationFailed("The logo must be a PNG, JPEG or WebP picture.")
        img = raw.convert("RGBA")
    except (UnidentifiedImageError, OSError):
        raise ValidationFailed("That file is not a picture.") from None
    img.thumbnail((400, 400))
    name = f"logo-{uuid.uuid4().hex[:12]}.png"
    img.save(_logo_dir() / name, "PNG")
    school = await db.get(School, 1)
    if school is None:
        raise ValidationFailed("Save the school's name first.")
    old, school.logo = school.logo, name
    if old:
        (_logo_dir() / old).unlink(missing_ok=True)
    await record(db, "setup.logo", actor=user, entity_type="school", entity_id="1", summary="School logo changed", request=request)
    from app.web import brand

    brand.forget()
    return {"ok": True}


@router.delete("/api/v1/setup/logo", summary="Remove the school's logo", tags=["setup"])
async def remove_logo(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    school = await db.get(School, 1)
    if school and school.logo:
        (_logo_dir() / school.logo).unlink(missing_ok=True)
        school.logo = ""
        await record(db, "setup.logo", actor=user, entity_type="school", entity_id="1", summary="School logo removed", request=request)
        from app.web import brand

        brand.forget()
    return {"ok": True}


@router.get("/school-logo", include_in_schema=False)
async def logo(db: AsyncSession = Depends(get_db)):
    school = await db.get(School, 1)
    p = (_logo_dir() / school.logo) if school and school.logo else None
    if p is None or not p.is_file():
        return Response(status_code=404)
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})
