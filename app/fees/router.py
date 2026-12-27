"""Fee setup (Phase 2a): the school's fee rules, the kinds of fee, the amounts per session and class, and each
student's own terms (transport and discounts). School admins change the setup; Accounts see it and set students' terms."""
from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth.models import Role, User
from app.core.db import get_db
from app.core.deps import require
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.fees import service as fs
from app.fees.models import FeeAmount, FeeHead, Kind, StudentFee
from app.school.models import SchoolClass, Section, Session
from app.students import service as sv
from app.students.models import Student
from app.students.router import today as school_today

router = APIRouter(prefix="/api/v1/fees", tags=["fees"])
admin = require(Role.ADMIN)
office = require(Role.ADMIN, Role.ACCOUNTS)
viewer = require(*sv.STAFF)


def clean(v: str) -> str:
    return " ".join((v or "").split())


def _rules_out(r) -> dict:
    return {k: getattr(r, k) for k in ("due_day", "fine_per_day", "fine_cap", "sibling_percent", "staff_child_percent", "bank_name", "bank_branch",
                                       "account_title", "account_no", "challan_note")}


def _head_out(h: FeeHead) -> dict:
    return {"id": str(h.id), "name": h.name, "kind": h.kind, "kind_label": Kind.LABELS[h.kind], "months": fs.month_numbers(h.months),
            "is_tuition": h.is_tuition, "is_active": h.is_active, "position": h.position, "refundable": h.refundable}


# ------------------------------------------------------------------ reading
@router.get("/setup", summary="The fee rules, kinds of fee, and the amounts of one session (the current one if none is given)")
async def setup(session_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(require(Role.ADMIN, Role.ACCOUNTS, Role.PRINCIPAL))) -> dict:
    rules = await fs.settings_row(db)
    heads = (await db.execute(select(FeeHead).order_by(FeeHead.position, FeeHead.name))).scalars().all()
    sessions = (await db.execute(select(Session).order_by(Session.starts_on.desc()))).scalars().all()
    shown = next((s for s in sessions if s.id == session_id), None) or next((s for s in sessions if s.is_current), None)
    classes = (await db.execute(select(SchoolClass).order_by(SchoolClass.position, SchoolClass.name))).scalars().all()
    amounts = (await db.execute(select(FeeAmount).where(FeeAmount.session_id == shown.id))).scalars().all() if shown else []
    return {"rules": _rules_out(rules), "heads": [_head_out(h) for h in heads], "kinds": Kind.LABELS, "months": fs.MONTHS,
            "sessions": [{"id": str(s.id), "name": s.name, "current": s.is_current} for s in sessions],
            "session_id": str(shown.id) if shown else None,
            "classes": [{"id": str(c.id), "name": c.name} for c in classes],
            "amounts": [{"class_id": str(a.class_id), "head_id": str(a.head_id), "amount": a.amount} for a in amounts],
            "can_change": Role.ADMIN in user.role_codes}


# ------------------------------------------------------------------ the rules
class RulesIn(BaseModel):
    due_day: int = Field(ge=1, le=28)
    fine_per_day: int = Field(ge=0, le=100000)
    fine_cap: int = Field(ge=0, le=10000000)
    sibling_percent: int = Field(ge=0, le=100)
    staff_child_percent: int = Field(ge=0, le=100)
    bank_name: str = Field(default="", max_length=120)
    bank_branch: str = Field(default="", max_length=120)
    account_title: str = Field(default="", max_length=120)
    account_no: str = Field(default="", max_length=40)
    challan_note: str = Field(default="", max_length=300)


@router.put("/rules", summary="Change the fee rules: due day, late fine, discounts, the bank")
async def save_rules(body: RulesIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    r = await fs.settings_row(db)
    before = _rules_out(r)
    for k, v in body.model_dump().items():
        setattr(r, k, clean(v) if isinstance(v, str) else v)
    after = _rules_out(r)
    changed = [k for k in after if after[k] != before[k]]
    if changed:
        await record(db, "fees.rules", actor=user, entity_type="fee_settings", entity_id="1", request=request,
                     summary="Fee rules changed: " + ", ".join(k.replace("_", " ") for k in changed),
                     details={k: [before[k], after[k]] for k in changed})
    return {"rules": after, "changed": changed}


# ------------------------------------------------------------------ kinds of fee
class HeadIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    kind: str
    months: list[int] = Field(default_factory=list)
    is_tuition: bool = False
    is_active: bool = True
    refundable: bool = False          # a security deposit (given back on leaving)


async def _check_head(db: AsyncSession, body: HeadIn, head_id: uuid.UUID | None = None) -> tuple[str, str]:
    name = clean(body.name)
    if body.kind not in Kind.ALL:
        raise ValidationFailed("Choose when the fee is charged.")
    months = sorted({m for m in body.months if 1 <= m <= 12}, key=lambda m: (m < 4, m))       # April first, as the school year
    if body.kind == Kind.MONTHS and not months:
        raise ValidationFailed("Choose the months this fee is charged in.")
    if body.is_tuition and body.kind != Kind.MONTHLY:
        raise ValidationFailed("The tuition fee is charged every month.")
    same = (await db.execute(select(FeeHead).where(FeeHead.name.ilike(name)))).scalar_one_or_none()
    if same is not None and same.id != head_id:
        raise Conflict(f"There is already a fee called {same.name}.")
    return name, ",".join(str(m) for m in months) if body.kind == Kind.MONTHS else ""


async def _only_tuition(db: AsyncSession, keep: FeeHead) -> None:
    if keep.is_tuition:
        for h in (await db.execute(select(FeeHead).where(FeeHead.is_tuition, FeeHead.id != keep.id))).scalars():
            h.is_tuition = False


@router.post("/heads", summary="Add a kind of fee")
async def add_head(body: HeadIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    await fs.settings_row(db)
    name, months = await _check_head(db, body)
    last = (await db.execute(select(FeeHead.position).order_by(FeeHead.position.desc()).limit(1))).scalar_one_or_none()
    h = FeeHead(name=name, kind=body.kind, months=months, is_tuition=body.is_tuition, is_active=body.is_active, position=(last or 0) + 1,
                refundable=body.refundable and not body.is_tuition)
    db.add(h)
    await db.flush()
    await _only_tuition(db, h)
    await record(db, "fees.head", actor=user, entity_type="fee_head", entity_id=str(h.id), summary=f"Kind of fee added: {name}", request=request)
    return _head_out(h)


@router.put("/heads/{head_id}", summary="Change a kind of fee (a fee that is not charged any more is turned off, not deleted)")
async def change_head(head_id: uuid.UUID, body: HeadIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    h = await db.get(FeeHead, head_id)
    if h is None:
        raise NotFound("That kind of fee is not there.")
    name, months = await _check_head(db, body, h.id)
    h.name, h.kind, h.months, h.is_tuition, h.is_active = name, body.kind, months, body.is_tuition, body.is_active
    h.refundable = body.refundable and not body.is_tuition
    await _only_tuition(db, h)
    await record(db, "fees.head", actor=user, entity_type="fee_head", entity_id=str(h.id), request=request,
                 summary=f"Kind of fee changed: {name}" + ("" if body.is_active else " (turned off)"))
    return _head_out(h)


# ------------------------------------------------------------------ amounts
class AmountIn(BaseModel):
    class_id: uuid.UUID
    head_id: uuid.UUID
    amount: int | None = Field(default=None, ge=0, le=10000000)     # None or 0 = not charged


class AmountsIn(BaseModel):
    session_id: uuid.UUID
    items: list[AmountIn] = Field(max_length=5000)


@router.put("/amounts", summary="Save fee amounts for a session (only the ones sent change)")
async def save_amounts(body: AmountsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    if await db.get(Session, body.session_id) is None:
        raise NotFound("That session is not there.")
    have = {(a.class_id, a.head_id): a for a in (await db.execute(select(FeeAmount).where(FeeAmount.session_id == body.session_id))).scalars()}
    changed = 0
    for it in body.items:
        key, amount = (it.class_id, it.head_id), it.amount or 0
        row = have.get(key)
        if row is None and amount:
            db.add(FeeAmount(session_id=body.session_id, class_id=it.class_id, head_id=it.head_id, amount=amount))
            changed += 1
        elif row is not None and row.amount != amount:
            if amount:
                row.amount = amount
            else:
                await db.delete(row)
            changed += 1
    if changed:
        sess = await db.get(Session, body.session_id)
        await record(db, "fees.amounts", actor=user, entity_type="session", entity_id=str(body.session_id), request=request,
                     summary=f"Fee amounts for {sess.name if sess else ''}: {changed} changed")
    return {"changed": changed}


class CopyIn(BaseModel):
    from_session_id: uuid.UUID
    to_session_id: uuid.UUID
    increase_percent: int = Field(default=0, ge=0, le=100)      # e.g. 10 = every amount 10% more, rounded to the nearest 10 rupees


@router.post("/amounts/copy", summary="Copy every amount from one session to another (e.g. last year's fees, 10% more)")
async def copy_amounts(body: CopyIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    src, dst = await db.get(Session, body.from_session_id), await db.get(Session, body.to_session_id)
    if src is None or dst is None or src.id == dst.id:
        raise ValidationFailed("Choose two different sessions.")
    if (await db.execute(select(FeeAmount.id).where(FeeAmount.session_id == dst.id).limit(1))).first():
        raise Conflict(f"{dst.name} already has fee amounts: change them there instead of copying.")
    n = 0
    for a in (await db.execute(select(FeeAmount).where(FeeAmount.session_id == src.id))).scalars():
        amount = a.amount if not body.increase_percent else int(round(a.amount * (100 + body.increase_percent) / 100 / 10.0)) * 10
        db.add(FeeAmount(session_id=dst.id, class_id=a.class_id, head_id=a.head_id, amount=amount))
        n += 1
    await record(db, "fees.amounts", actor=user, entity_type="session", entity_id=str(dst.id), request=request,
                 summary=f"Fee amounts copied from {src.name} to {dst.name}" + (f", {body.increase_percent}% more" if body.increase_percent else ""))
    return {"copied": n}


# ------------------------------------------------------------------ one student's terms
async def _student(db: AsyncSession, user: User, student_id: uuid.UUID) -> Student:
    s = await db.get(Student, student_id)
    if s is None:
        raise NotFound("That student is not there.")
    return s


def _terms_out(t: StudentFee | None) -> dict:
    return {"transport": t.transport if t else 0, "staff_child": t.staff_child if t else False,
            "scholarship_percent": t.scholarship_percent if t else 0, "fixed_discount": t.fixed_discount if t else 0,
            "no_sibling_discount": t.no_sibling_discount if t else False, "note": t.note if t else ""}


@router.get("/students/{student_id}", summary="One student's fee terms, and what they pay this month and in the coming months")
async def student_fees(student_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(viewer)) -> dict:
    s = await _student(db, user, student_id)
    rules = await fs.settings_row(db)
    today = school_today()
    sec = await db.get(Section, s.section_id) if s.section_id else None
    sess = await db.get(Session, sec.session_id) if sec else None
    start = max(date(today.year, today.month, 1), sess.starts_on.replace(day=1)) if sess else date(today.year, today.month, 1)
    end = sess.ends_on if sess else start                       # the months of the student's session: next session's fees may differ
    months: list[dict] = []
    d = start
    while d <= end and len(months) < 12:
        m = await fs.fee_for_month(db, s, d)
        months.append({"month": d.isoformat(), "name": fs.month_name(d), **fs.as_dict(m)})
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    admission = await fs.fee_for_month(db, s, today, with_admission=True)
    regular = (await fs.fee_for_month(db, s, today)).lines
    once = [ln for ln in admission.lines if ln not in regular]
    return {"terms": _terms_out(await db.get(StudentFee, s.id)), "session": sess.name if sess else None, "sibling_place": await fs.sibling_place(db, s),
            "rules": {"sibling_percent": rules.sibling_percent, "staff_child_percent": rules.staff_child_percent, "due_day": rules.due_day},
            "months": months, "admission_fees": [{"name": n, "amount": a} for n, a in once],
            "can_change": bool({Role.ADMIN, Role.ACCOUNTS} & set(user.role_codes))}


class TermsIn(BaseModel):
    transport: int = Field(ge=0, le=1000000)
    staff_child: bool = False
    scholarship_percent: int = Field(ge=0, le=100)
    fixed_discount: int = Field(ge=0, le=10000000)
    no_sibling_discount: bool = False
    note: str = Field(default="", max_length=200)


@router.put("/students/{student_id}", summary="Set one student's transport and discounts")
async def save_student_fees(student_id: uuid.UUID, body: TermsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    s = await _student(db, user, student_id)
    t = await db.get(StudentFee, s.id)
    before = _terms_out(t)
    if t is None:
        t = StudentFee(student_id=s.id)
        db.add(t)
    for k, v in body.model_dump().items():
        setattr(t, k, clean(v) if isinstance(v, str) else v)
    if (t.scholarship_percent or t.fixed_discount or t.staff_child) and len(t.note) < 3:
        raise ValidationFailed("Write why this student gets the discount (for example: Scholarship, 1st in Class 8).")
    after = _terms_out(t)
    changed = [k for k in after if after[k] != before[k]]
    if changed:
        await record(db, "fees.student", actor=user, entity_type="student", entity_id=str(s.id), request=request,
                     summary=f"Fee terms of {s.admission_no} {s.full_name}: " + ", ".join(k.replace("_", " ") for k in changed),
                     details={k: [before[k], after[k]] for k in changed})
    return {"terms": after, "changed": changed}


# ------------------------------------------------------------------ the Fees page (vist_lms's): its tiles and the discounts list
@router.get("/overview", summary="The Fees page's tiles: this month's billing and collection, what is outstanding and overdue")
async def overview(db: AsyncSession = Depends(get_db), user: User = Depends(viewer)) -> dict:
    from sqlalchemy import func

    from app.fees.challans import LIVE
    from app.fees.models import Challan, ChallanStatus, Payment
    day = school_today()
    first = day.replace(day=1)
    billed = (await db.execute(select(func.coalesce(func.sum(Challan.fees), 0)).where(Challan.month == first, Challan.status != ChallanStatus.CANCELLED))).scalar_one()
    pays = (await db.execute(select(func.coalesce(func.sum(Payment.amount + Payment.fine), 0), func.count())
                             .where(Payment.paid_on >= first, Payment.paid_on <= day, Payment.cancelled.is_(False)))).one()
    live = (await db.execute(select(Challan).where(Challan.status.in_(LIVE)))).scalars().all()
    late = [c for c in live if c.due_on < day]
    heads = (await db.execute(select(func.count()).select_from(FeeHead).where(FeeHead.is_active))).scalar_one()
    return {"month": fs.month_name(first), "billed": int(billed), "collected": int(pays[0]), "receipts": int(pays[1]),
            "outstanding": sum(c.balance for c in live), "open_challans": len(live),
            "overdue": sum(c.balance for c in late), "overdue_students": len({c.student_id for c in late}), "kinds": int(heads)}


@router.get("/discounts", summary="Every studying student with a scholarship, fixed discount, staff child discount or transport")
async def discounts(db: AsyncSession = Depends(get_db), user: User = Depends(viewer)) -> dict:
    from sqlalchemy import or_

    from app.students.models import Status
    rows = (await db.execute(select(StudentFee, Student).join(Student, Student.id == StudentFee.student_id)
                             .where(Student.status == Status.ACTIVE,
                                    or_(StudentFee.scholarship_percent > 0, StudentFee.fixed_discount > 0, StudentFee.staff_child,
                                        StudentFee.transport > 0, StudentFee.no_sibling_discount))
                             .order_by(Student.full_name))).all()
    from app.school.models import ClassGroup
    from app.students.router import _label
    secs = {s.id: s for s in (await db.execute(select(Section))).scalars()}
    classes = {c.id: c for c in (await db.execute(select(SchoolClass))).scalars()}
    groups = {g.id: g for g in (await db.execute(select(ClassGroup))).scalars()}
    items = []
    for t, s in rows:
        sec = secs.get(s.section_id) if s.section_id else None
        kinds = ([f"Scholarship {t.scholarship_percent}%"] if t.scholarship_percent else []) + ([f"Rs {t.fixed_discount:,} off a month"] if t.fixed_discount else []) + \
                (["Staff child"] if t.staff_child else []) + (["No sibling discount"] if t.no_sibling_discount else [])
        items.append({"student_id": str(s.id), "name": s.full_name, "admission_no": s.admission_no,
                      "class": _label(classes[sec.class_id], groups.get(sec.group_id) if sec.group_id else None, sec) if sec else "", "discounts": kinds, "transport": t.transport, "note": t.note})
    return {"items": items, "with_discount": sum(1 for i in items if i["discounts"] and i["discounts"] != ["No sibling discount"]),
            "with_transport": sum(1 for i in items if i["transport"])}
