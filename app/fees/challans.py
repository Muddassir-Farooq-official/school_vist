"""Fee challans (Phase 2b): a challan each month for every studying student, and the admission challan (admission fee with
the first month's fees). What is not paid on a student's last challan goes on their next one as arrears, and the old one is
marked "moved to next challan". A challan prints in three copies (bank, school, parent). Accounts and school admins make,
print and cancel challans; the principal can see them."""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth.models import Role, User
from app.core.db import get_db
from app.core.deps import require
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.fees import service as fs
from app.fees.models import Challan, ChallanKind, ChallanLine, ChallanStatus as CS, ChargeStatus, Credit, FeeSettings, StudentCharge
from app.school.models import ClassGroup, School, SchoolClass, Section, Session
from app.students import service as sv
from app.students.models import Family, Status, Student
from app.students.router import today as school_today

router = APIRouter(prefix="/api/v1/fees/challans", tags=["fee challans"])
office = require(Role.ADMIN, Role.ACCOUNTS)
viewer = require(*sv.STAFF)
LIVE = (CS.OPEN, CS.PART)              # a challan that can still be paid
GRACE_DAYS = 7                         # a challan made on or after its month's due day is due this many days after it is made


async def next_number(db: AsyncSession, year: int) -> tuple[str, int]:
    n: int = (await db.execute(text("INSERT INTO challan_counters (year, last) VALUES (:y, 1) ON CONFLICT (year) DO UPDATE "
                                    "SET last = challan_counters.last + 1 RETURNING last"), {"y": year})).scalar_one()
    return f"FC-{year}-{n:06d}", n


def due_date(month: date, issued: date, rules: FeeSettings) -> date:
    due = date(month.year, month.month, rules.due_day)
    return due if issued < due else issued + timedelta(days=GRACE_DAYS)


def month_of(text_: str) -> date:
    try:
        y, m = (int(x) for x in text_.split("-")[:2])
        return date(y, m, 1)
    except (ValueError, TypeError):
        raise ValidationFailed("Choose the month, like 2026-12.") from None


async def class_label(db: AsyncSession, sec: Section | None) -> str:
    if sec is None:
        return ""
    cls = await db.get(SchoolClass, sec.class_id)
    g = await db.get(ClassGroup, sec.group_id) if sec.group_id else None
    return f"{cls.name if cls else ''}{' ' + g.name if g else ''} - {sec.letter}"


async def make_one(db: AsyncSession, user: User, s: Student, month: date, *, kind: str = ChallanKind.MONTHLY) -> Challan | None:
    """A challan for one student for one month; None when there is nothing to charge. Their unpaid challans move onto it."""
    fee = await fs.fee_for_month(db, s, month, with_admission=kind == ChallanKind.ADMISSION)
    if fee.problem:
        raise ValidationFailed(fee.problem)
    older = (await db.execute(select(Challan).where(Challan.student_id == s.id, Challan.status.in_(LIVE)).with_for_update())).scalars().all()
    arrears = sum(c.balance for c in older)
    # fines and charges given to the student (11.9) that may go on this month's challan
    extra = (await db.execute(select(StudentCharge).where(StudentCharge.student_id == s.id, StudentCharge.status == ChargeStatus.WAITING,
                                                          StudentCharge.month <= month).order_by(StudentCharge.created_at))).scalars().all()
    if not fee.lines and not arrears and not extra:
        return None
    rules = await fs.settings_row(db)
    sec = await db.get(Section, s.section_id) if s.section_id else None
    assert sec is not None
    issued = school_today()
    number, serial = await next_number(db, issued.year)
    c = Challan(number=number, year=issued.year, serial=serial, kind=kind, student_id=s.id, session_id=sec.session_id,
                section_id=sec.id, class_label=await class_label(db, sec), month=month, issued_on=issued, due_on=due_date(month, issued, rules),
                fees=fee.total + sum(x.amount for x in extra), arrears=arrears, fine_per_day=rules.fine_per_day, fine_cap=rules.fine_cap, created_by=user.id)
    db.add(c)
    await db.flush()
    pos = 0
    for name, amount in fee.lines:
        db.add(ChallanLine(challan_id=c.id, name=name, amount=amount, position=pos)); pos += 1
    if fee.discount:
        db.add(ChallanLine(challan_id=c.id, name=fee.discount.label, amount=-fee.discount.amount, position=pos)); pos += 1
    for x in extra:
        db.add(ChallanLine(challan_id=c.id, name=charge_line(x), amount=x.amount, position=pos)); pos += 1
        x.status, x.challan_id = ChargeStatus.ON_CHALLAN, c.id
    # credit kept from a refund (11.10) comes off this month's fees
    credit = (await db.execute(select(func.coalesce(func.sum(Credit.amount), 0)).where(Credit.student_id == s.id))).scalar_one()
    use = min(int(credit), c.fees)
    if use > 0:
        db.add(ChallanLine(challan_id=c.id, name="Credit (from a refund)", amount=-use, position=pos)); pos += 1
        c.fees -= use
        db.add(Credit(student_id=s.id, amount=-use, challan_id=c.id, note=f"Used on challan {c.number}"))
    if arrears:
        months = ", ".join(fs.month_name(o.month) for o in sorted(older, key=lambda o: o.month))
        db.add(ChallanLine(challan_id=c.id, name=f"Arrears ({months})"[:80], amount=arrears, position=pos))
    for o in older:
        o.status, o.carried_to = CS.CARRIED, c.id
    return c


def charge_line(x: StudentCharge) -> str:
    return (f"{x.name}" + (f" ({x.days} days)" if x.days else "") + (f": {x.batch}" if x.batch else ""))[:80]


# ------------------------------------------------------------------ reading
def _out(c: Challan, s: Student | None = None) -> dict:
    return {"id": str(c.id), "number": c.number, "kind": c.kind, "month": c.month.isoformat(), "month_name": fs.month_name(c.month),
            "issued_on": c.issued_on.isoformat(), "due_on": c.due_on.isoformat(), "fees": c.fees, "arrears": c.arrears, "total": c.total,
            "paid": c.paid, "fine_paid": c.fine_paid, "balance": c.balance if c.status in LIVE else 0, "status": c.status,
            "status_label": CS.LABELS[c.status], "class": c.class_label, "prints": c.prints, "cancel_reason": c.cancel_reason,
            "carried_to": str(c.carried_to) if c.carried_to else None,
            **({"student_id": str(s.id), "student": s.full_name, "admission_no": s.admission_no} if s else {})}


@router.get("", summary="Challans of a month (or all months), by class, section, status or a name / number")
async def list_challans(month: str = "", class_id: uuid.UUID | None = None, section_id: uuid.UUID | None = None,
                        status: str = "", q: str = "", page: int = 1, size: int = 100, db: AsyncSession = Depends(get_db), user: User = Depends(viewer)) -> dict:
    size = max(1, min(size, 500))
    query = select(Challan, Student).join(Student, Student.id == Challan.student_id)
    if month:
        query = query.where(Challan.month == month_of(month))
    if section_id:
        query = query.where(Challan.section_id == section_id)
    if class_id:
        query = query.join(Section, Section.id == Challan.section_id).where(Section.class_id == class_id)
    if status == "UNPAID":
        query = query.where(Challan.status.in_(LIVE))
    elif status in CS.ALL:
        query = query.where(Challan.status == status)
    term = sv.clean(q)
    if term:
        query = query.where(or_(Student.full_name.ilike(f"%{term}%"), Student.admission_no.ilike(f"%{term}%"), Challan.number.ilike(f"%{term}%")))
    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    sub = query.where(Challan.status != CS.CANCELLED).with_only_columns(Challan.fees, Challan.arrears, Challan.paid).subquery()
    sums = (await db.execute(select(func.coalesce(func.sum(sub.c.fees + sub.c.arrears), 0), func.coalesce(func.sum(sub.c.paid), 0)))).one()
    rows = (await db.execute(query.order_by(Challan.month.desc(), Challan.class_label, Student.full_name).offset((max(page, 1) - 1) * size).limit(size))).all()
    return {"total": total, "page": page, "size": size, "asked": int(sums[0]), "received": int(sums[1]),
            "items": [_out(c, s) for c, s in rows], "statuses": CS.LABELS}


@router.get("/options", summary="The months of the current session and classes, for the challans page")
async def options(db: AsyncSession = Depends(get_db), user: User = Depends(viewer)) -> dict:
    cur = (await db.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    now = school_today()
    months: list[dict] = []
    if cur:
        d = cur.starts_on.replace(day=1)
        while d <= cur.ends_on:
            months.append({"value": d.strftime("%Y-%m"), "name": fs.month_name(d), "can_make": d <= date(now.year, now.month, 1) + timedelta(days=62)})
            d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    classes = (await db.execute(select(SchoolClass).order_by(SchoolClass.position, SchoolClass.name))).scalars().all()
    return {"months": months, "this_month": now.strftime("%Y-%m"), "session": cur.name if cur else None,
            "classes": [{"id": str(c.id), "name": c.name} for c in classes],
            "can_make": bool({Role.ADMIN, Role.ACCOUNTS} & set(user.role_codes))}


async def _challan(db: AsyncSession, user: User, challan_id: uuid.UUID) -> Challan:
    c = await db.get(Challan, challan_id)
    if c is None:
        raise NotFound("That challan is not there.")
    return c


async def printable(db: AsyncSession, c: Challan) -> dict:
    """Everything printed on a challan."""
    s = await db.get(Student, c.student_id)
    assert s is not None
    fam = await db.get(Family, s.family_id)
    school = await db.get(School, 1)
    rules = await fs.settings_row(db)
    lines = (await db.execute(select(ChallanLine).where(ChallanLine.challan_id == c.id).order_by(ChallanLine.position))).scalars().all()
    late = c.fine_per_day and c.status in LIVE
    return {**_out(c, s), "lines": [{"name": ln.name, "amount": ln.amount} for ln in lines],
            "father_name": fam.father_name if fam else "", "school": {"name": school.name if school else "", "address": school.address if school else "",
            "phone": school.phone if school else "", "has_logo": bool(school and school.logo)},
            "bank": {k: getattr(rules, k) for k in ("bank_name", "bank_branch", "account_title", "account_no")}, "note": rules.challan_note,
            "fine_per_day": c.fine_per_day, "fine_cap": c.fine_cap, "late_text": (f"After {c.due_on.strftime('%d/%m/%Y')}: Rs {c.fine_per_day} for each day late"
                                                                                + (f", up to Rs {c.fine_cap}" if c.fine_cap else "") + ".") if late else ""}


@router.get("/{challan_id}", summary="One challan with its lines, as printed")
async def get_challan(challan_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(viewer)) -> dict:
    return await printable(db, await _challan(db, user, challan_id))


class PrintIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


@router.post("/print", summary="Several challans to print together (counted as printed)")
async def print_many(body: PrintIn, db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    out = []
    for i in body.ids:
        c = await _challan(db, user, i)
        c.prints += 1
        out.append(await printable(db, c))
    return {"items": out}


# ------------------------------------------------------------------ making
class MakeIn(BaseModel):
    month: str
    class_id: uuid.UUID | None = None
    section_id: uuid.UUID | None = None


@router.post("/make", summary="Make the month's challans for every studying student who has none for that month yet")
async def make(body: MakeIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    month = month_of(body.month)
    cur = (await db.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    if cur is None or not (cur.starts_on.replace(day=1) <= month <= cur.ends_on):
        raise ValidationFailed("Challans are made for a month of the current session.")
    now = school_today()
    if month > date(now.year, now.month, 1) + timedelta(days=62):
        raise ValidationFailed("Challans can be made at most one month ahead.")
    query = (select(Student).join(Section, Section.id == Student.section_id)
             .where(Student.status == Status.ACTIVE, Section.session_id == cur.id).order_by(Section.class_id, Section.letter, Student.roll_no))
    if body.class_id:
        query = query.where(Section.class_id == body.class_id)
    if body.section_id:
        query = query.where(Student.section_id == body.section_id)
    students = (await db.execute(query)).scalars().all()
    have = set((await db.execute(select(Challan.student_id).where(Challan.month == month, Challan.status != CS.CANCELLED))).scalars())
    made, nothing, ids = 0, [], []
    for s in students:
        if s.id in have:
            continue
        c = await make_one(db, user, s, month)
        if c is None:
            nothing.append(f"{s.admission_no} {s.full_name}")
        else:
            made += 1
            ids.append(str(c.id))
    if made:
        await record(db, "fees.challans", actor=user, entity_type="month", entity_id=month.isoformat(), request=request,
                     summary=f"Challans made for {fs.month_name(month)}: {made}")
    return {"made": made, "already": len([s for s in students if s.id in have]), "nothing_to_charge": nothing[:50],
            "nothing_count": len(nothing), "ids": ids}


@router.post("/admission/{student_id}", summary="The admission challan of a new student: the admission fee with this month's fees")
async def admission_challan(student_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    s = await db.get(Student, student_id)
    if s is None:
        raise NotFound("That student is not there.")
    if s.status != Status.ACTIVE:
        raise ValidationFailed("Only a student who is studying gets an admission challan.")
    if (await db.execute(select(Challan.id).where(Challan.student_id == s.id, Challan.kind == ChallanKind.ADMISSION, Challan.status != CS.CANCELLED))).first():
        raise Conflict("This student already has an admission challan.")
    now = school_today()
    month = date(now.year, now.month, 1)
    if (await db.execute(select(Challan.id).where(Challan.student_id == s.id, Challan.month == month, Challan.status != CS.CANCELLED))).first():
        raise Conflict(f"This student already has a challan for {fs.month_name(month)}: cancel it first to put the admission fee on a new one.")
    c = await make_one(db, user, s, month, kind=ChallanKind.ADMISSION)
    if c is None:
        raise ValidationFailed("There is nothing to charge: set the admission fee and monthly fees for this class on the Fees page (Amounts by class).")
    await record(db, "fees.challans", actor=user, entity_type="challan", entity_id=str(c.id), request=request,
                 summary=f"Admission challan {c.number} for {s.admission_no} {s.full_name}")
    return _out(c, s)


class CancelIn(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


@router.post("/{challan_id}/cancel", summary="Cancel a challan nothing is paid on; challans whose arrears it carried can be paid again")
async def cancel(challan_id: uuid.UUID, body: CancelIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    c = await _challan(db, user, challan_id)
    if c.status != CS.OPEN or c.paid or c.fine_paid:
        raise ValidationFailed("Only a challan nothing is paid on can be cancelled.")
    for o in (await db.execute(select(Challan).where(Challan.carried_to == c.id))).scalars():
        o.status, o.carried_to = (CS.PART if o.paid else CS.OPEN), None
    c.status, c.cancel_reason = CS.CANCELLED, sv.clean(body.reason)
    for x in (await db.execute(select(StudentCharge).where(StudentCharge.challan_id == c.id, StudentCharge.status == ChargeStatus.ON_CHALLAN))).scalars():
        x.status, x.challan_id = ChargeStatus.WAITING, None                 # its fines and charges wait for the next challan again
    for cr in (await db.execute(select(Credit).where(Credit.challan_id == c.id, Credit.amount < 0))).scalars():
        await db.delete(cr)                                                 # credit it used is given back
    s = await db.get(Student, c.student_id)
    await record(db, "fees.challan_cancel", actor=user, entity_type="challan", entity_id=str(c.id), request=request,
                 summary=f"Challan {c.number} cancelled ({s.admission_no if s else ''}): {c.cancel_reason}")
    return _out(c, s)


@router.get("/student/{student_id}", summary="One student's challans, newest first")
async def student_challans(student_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(viewer)) -> dict:
    s = await db.get(Student, student_id)
    if s is None:
        raise NotFound("That student is not there.")
    rows = (await db.execute(select(Challan).where(Challan.student_id == s.id).order_by(Challan.month.desc(), Challan.serial.desc()))).scalars().all()
    owed = sum(c.balance for c in rows if c.status in LIVE)
    has_adm = any(c.kind == ChallanKind.ADMISSION and c.status != CS.CANCELLED for c in rows)
    return {"items": [_out(c) for c in rows], "owed": owed, "can_make_admission": not has_adm and s.status == Status.ACTIVE,
            "can_change": bool({Role.ADMIN, Role.ACCOUNTS} & set(user.role_codes))}
