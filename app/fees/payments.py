"""Fee payments (Phase 2c): money taken against a student's open challan, in full or in part, in cash at the school or at
the bank; the late fine worked out on the day paid (Accounts and school admins may take less, or none, with a reason);
numbered receipts; the day's cash book; the list of students who have not paid; and what a parent sees."""
from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth.models import Role, User
from app.core.db import get_db
from app.core.deps import ready_user, require
from app.core.errors import NotAllowed, NotFound, ValidationFailed
from app.fees import service as fs
from app.fees.challans import LIVE, printable
from app.fees.models import Challan, ChallanStatus as CS, Method, Payment
from app.school.models import Campus, School
from app.students import service as sv
from app.students.models import Family, Student
from app.students.router import today as school_today

router = APIRouter(prefix="/api/v1/fees", tags=["fee payments"])
office = require(Role.ADMIN, Role.ACCOUNTS)
viewer = require(*sv.STAFF)
admin = require(Role.ADMIN)


def fine_for(c: Challan, on: date) -> int:
    """The late fine still due on a challan if paid on that day (fine already paid on it is taken off)."""
    if not c.fine_per_day or on <= c.due_on:
        return 0
    f = (on - c.due_on).days * c.fine_per_day
    if c.fine_cap:
        f = min(f, c.fine_cap)
    return max(f - c.fine_paid, 0)


def _status(c: Challan) -> str:
    return CS.PAID if c.paid >= c.total else CS.PART if c.paid or c.fine_paid else CS.OPEN


async def next_receipt(db: AsyncSession, year: int) -> tuple[str, int]:
    n: int = (await db.execute(text("INSERT INTO receipt_counters (year, last) VALUES (:y, 1) ON CONFLICT (year) DO UPDATE "
                                    "SET last = receipt_counters.last + 1 RETURNING last"), {"y": year})).scalar_one()
    return f"RC-{year}-{n:06d}", n


async def _challan_in_scope(db: AsyncSession, user: User, challan_id: uuid.UUID) -> Challan:
    c = await db.get(Challan, challan_id)
    if c is None or not sv.in_scope(user, c.campus_id):
        raise NotFound("That challan is not there (or is on a campus you do not look after).")
    return c


# ------------------------------------------------------------------ the counter: what is due, and taking it
@router.get("/due", summary="Find the open challan of a student (by name, admission no. or challan no.) and what is due today")
async def find_due(q: str, on: date | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    term = sv.clean(q)
    if len(term) < 2:
        return {"items": []}
    day = on or school_today()
    query = (select(Challan, Student).join(Student, Student.id == Challan.student_id).where(Challan.status.in_(LIVE))
             .where(or_(Student.full_name.ilike(f"%{term}%"), Student.admission_no.ilike(f"%{term}%"), Challan.number.ilike(f"%{term}%"))))
    scope = sv.campus_scope(user)
    if scope is not None:
        query = query.where(Challan.campus_id.in_(scope or {uuid.UUID(int=0)}))
    rows = (await db.execute(query.order_by(Student.full_name).limit(20))).all()
    return {"items": [{"challan_id": str(c.id), "number": c.number, "student": s.full_name, "admission_no": s.admission_no, "class": c.class_label,
                       "month_name": fs.month_name(c.month), "balance": c.balance, "fine_due": fine_for(c, day)} for c, s in rows]}


@router.get("/due/{challan_id}", summary="One open challan: what is left to pay and the late fine on a day")
async def due(challan_id: uuid.UUID, on: date | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    c = await _challan_in_scope(db, user, challan_id)
    day = on or school_today()
    out = await printable(db, c)
    pays = (await db.execute(select(Payment).where(Payment.challan_id == c.id).order_by(Payment.paid_on, Payment.serial))).scalars().all()
    return {**out, "on": day.isoformat(), "fine_due": fine_for(c, day) if c.status in LIVE else 0, "days_late": max((day - c.due_on).days, 0),
            "payments": [_pay_out(p) for p in pays], "can_waive": True}


class PayIn(BaseModel):
    challan_id: uuid.UUID
    amount: int = Field(ge=0, le=100000000)          # towards fees and arrears
    fine: int = Field(default=0, ge=0, le=10000000)   # towards the late fine
    waive_reason: str = Field(default="", max_length=200)
    method: str = Method.CASH
    reference: str = Field(default="", max_length=60)
    paid_on: date | None = None


def _pay_out(p: Payment) -> dict:
    return {"id": str(p.id), "receipt_no": p.receipt_no, "paid_on": p.paid_on.isoformat(), "amount": p.amount, "fine": p.fine, "fine_due": p.fine_due,
            "total": p.amount + p.fine, "waive_reason": p.waive_reason, "method": p.method, "method_label": Method.LABELS[p.method],
            "reference": p.reference, "cancelled": p.cancelled, "cancel_reason": p.cancel_reason}


@router.post("/payments", status_code=201, summary="Take a payment (full or part) against an open challan; gives the receipt")
async def pay(body: PayIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    c = await _challan_in_scope(db, user, body.challan_id)
    (await db.execute(select(Challan.id).where(Challan.id == c.id).with_for_update())).first()
    await db.refresh(c)
    if c.status not in LIVE:
        raise ValidationFailed("This challan cannot be paid: it is " + CS.LABELS[c.status].lower() + ".")
    if body.method not in Method.ALL:
        raise ValidationFailed("Choose cash or bank.")
    now = school_today()
    day = body.paid_on or now
    if day > now:
        raise ValidationFailed("The day paid cannot be in the future.")
    if day < c.issued_on:
        raise ValidationFailed("The day paid cannot be before the challan was made (" + c.issued_on.strftime("%d/%m/%Y") + ").")
    ref = sv.clean(body.reference)
    if body.method == Method.BANK and len(ref) < 2:
        raise ValidationFailed("Write the bank's scroll or transaction number from the stamped copy.")
    fine_due = fine_for(c, day)
    if body.fine > fine_due:
        raise ValidationFailed(f"The late fine due is Rs {fine_due}; no more can be taken.")
    reason = sv.clean(body.waive_reason)
    if body.fine < fine_due and len(reason) < 3:
        raise ValidationFailed(f"The late fine due is Rs {fine_due}. To take less, write why.")
    if body.amount > c.balance:
        raise ValidationFailed(f"Only Rs {c.balance} is left to pay on this challan.")
    if body.amount + body.fine <= 0:
        raise ValidationFailed("Write the amount received.")
    number, serial = await next_receipt(db, now.year)
    s = await db.get(Student, c.student_id)
    assert s is not None
    p = Payment(receipt_no=number, year=now.year, serial=serial, challan_id=c.id, student_id=c.student_id, campus_id=c.campus_id, paid_on=day,
                amount=body.amount, fine=body.fine, fine_due=fine_due, waive_reason=reason if body.fine < fine_due else "", method=body.method,
                reference=ref, received_by=user.id)
    db.add(p)
    c.paid += body.amount
    c.fine_paid += body.fine
    if body.fine < fine_due:           # what was let off is not asked for again on this challan
        c.fine_paid += fine_due - body.fine
    c.status = _status(c)
    await db.flush()
    await record(db, "fees.payment", actor=user, entity_type="payment", entity_id=str(p.id), request=request,
                 summary=f"Receipt {number}: Rs {body.amount + body.fine} from {s.admission_no} {s.full_name} ({c.number})"
                 + (f", fine Rs {fine_due - body.fine} let off: {reason}" if body.fine < fine_due else ""))
    return {**_pay_out(p), "challan_status": c.status, "balance": c.balance}


class CancelIn(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


@router.post("/payments/{payment_id}/cancel", summary="Cancel a payment entered by mistake (school admins); the challan can be paid again")
async def cancel_payment(payment_id: uuid.UUID, body: CancelIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    p = await db.get(Payment, payment_id)
    if p is None or p.cancelled:
        raise NotFound("That payment is not there, or is already cancelled.")
    c = await db.get(Challan, p.challan_id)
    assert c is not None
    if c.status == CS.CARRIED:
        raise ValidationFailed("This challan has moved to a newer one. Cancel the newer challan first, or take the difference on it.")
    p.cancelled, p.cancel_reason = True, sv.clean(body.reason)
    c.paid -= p.amount
    c.fine_paid = max(c.fine_paid - p.fine - (p.fine_due - p.fine), 0)
    c.status = _status(c)
    await record(db, "fees.payment_cancel", actor=user, entity_type="payment", entity_id=str(p.id), request=request,
                 summary=f"Receipt {p.receipt_no} cancelled (Rs {p.amount + p.fine}): {p.cancel_reason}")
    return _pay_out(p)


# ------------------------------------------------------------------ receipts and the cash book
@router.get("/payments/{payment_id}", summary="One receipt, as printed")
async def receipt(payment_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    p = await db.get(Payment, payment_id)
    if p is None:
        raise NotFound("That receipt is not there.")
    if not (bool(set(sv.STAFF) & set(user.role_codes)) and sv.in_scope(user, p.campus_id)) and p.student_id not in await my_children(db, user):
        raise NotFound("That receipt is not there.")
    c = await db.get(Challan, p.challan_id)
    assert c is not None
    s = await db.get(Student, p.student_id)
    school = await db.get(School, 1)
    who = await db.get(User, p.received_by) if p.received_by else None
    return {**_pay_out(p), "challan": c.number, "month_name": fs.month_name(c.month), "class": c.class_label, "student": s.full_name if s else "",
            "admission_no": s.admission_no if s else "", "left": c.balance if c.status in LIVE else 0, "challan_status": CS.LABELS[c.status],
            "received_by": who.full_name if who else "", "school": {"name": school.name if school else "", "address": school.address if school else "",
                                                                   "phone": school.phone if school else "", "has_logo": bool(school and school.logo)}}


@router.get("/payments", summary="Payments received between two days (the cash book), by campus or way paid")
async def payments(start: date | None = None, end: date | None = None, method: str = "", campus_id: uuid.UUID | None = None,
                   db: AsyncSession = Depends(get_db), user: User = Depends(viewer)) -> dict:
    day = school_today()
    start, end = start or day, end or start or day
    query = (select(Payment, Student, Challan).join(Student, Student.id == Payment.student_id).join(Challan, Challan.id == Payment.challan_id)
             .where(Payment.paid_on >= start, Payment.paid_on <= end))
    scope = sv.campus_scope(user)
    if scope is not None:
        query = query.where(Payment.campus_id.in_(scope or {uuid.UUID(int=0)}))
    if method in Method.ALL:
        query = query.where(Payment.method == method)
    if campus_id:
        query = query.where(Payment.campus_id == campus_id)
    rows = (await db.execute(query.order_by(Payment.paid_on, Payment.serial).limit(2000))).all()
    live = [p for p, _, _ in rows if not p.cancelled]
    by = {m: sum(p.amount + p.fine for p in live if p.method == m) for m in Method.ALL}
    return {"start": start.isoformat(), "end": end.isoformat(), "count": len(live), "total": sum(by.values()), "fines": sum(p.fine for p in live),
            "by_method": by, "methods": Method.LABELS,
            "items": [{**_pay_out(p), "student": s.full_name, "admission_no": s.admission_no, "challan": c.number, "class": c.class_label} for p, s, c in rows]}


# ------------------------------------------------------------------ who has not paid
@router.get("/defaulters", summary="Students with an open challan past its due date, with what they owe")
async def defaulters(campus_id: uuid.UUID | None = None, class_label: str = "", db: AsyncSession = Depends(get_db), user: User = Depends(viewer)) -> dict:
    day = school_today()
    query = (select(Challan, Student, Family, Campus).join(Student, Student.id == Challan.student_id).join(Family, Family.id == Student.family_id)
             .join(Campus, Campus.id == Challan.campus_id).where(Challan.status.in_(LIVE), Challan.due_on < day))
    scope = sv.campus_scope(user)
    if scope is not None:
        query = query.where(Challan.campus_id.in_(scope or {uuid.UUID(int=0)}))
    if campus_id:
        query = query.where(Challan.campus_id == campus_id)
    rows = (await db.execute(query.order_by(Challan.class_label, Student.full_name))).all()
    items: list[dict] = [{"student_id": str(s.id), "student": s.full_name, "admission_no": s.admission_no, "father": f.father_name, "mobile": f.mobile,
              "class": c.class_label, "campus": cp.name, "challan_id": str(c.id), "challan": c.number, "month_name": fs.month_name(c.month),
              "due_on": c.due_on.isoformat(), "days_late": (day - c.due_on).days, "owed": c.balance, "fine_due": fine_for(c, day),
              "months": 1 + c.arrears // max(c.fees, 1) if c.arrears and c.fees else 1} for c, s, f, cp in rows]
    if class_label:
        items = [i for i in items if str(i["class"]).startswith(class_label)]
    return {"as_of": day.isoformat(), "count": len(items), "owed": sum(i["owed"] for i in items), "fines": sum(i["fine_due"] for i in items),
            "items": items, "classes": sorted({str(i["class"]).split(" - ")[0] for i in items})}


# ------------------------------------------------------------------ parents and students
async def my_children(db: AsyncSession, user: User) -> list[uuid.UUID]:
    fam = (await db.execute(select(Family.id).where(Family.parent_user_id == user.id))).scalars().all()
    q = select(Student.id).where(or_(Student.user_id == user.id, Student.family_id.in_(fam) if fam else Student.id.is_(None)))
    return list((await db.execute(q)).scalars())


@router.get("/my", summary="A parent's (or student's) challans and receipts, for each child")
async def mine(db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    if not {Role.PARENT, Role.STUDENT} & set(user.role_codes):
        raise NotAllowed("This is for parents and students.")
    day = school_today()
    out = []
    for sid in await my_children(db, user):
        s = await db.get(Student, sid)
        assert s is not None
        chs = (await db.execute(select(Challan).where(Challan.student_id == sid, Challan.status != CS.CANCELLED)
                                .order_by(Challan.month.desc(), Challan.serial.desc()).limit(12))).scalars().all()
        pays = (await db.execute(select(Payment).where(Payment.student_id == sid, Payment.cancelled.is_(False))
                                 .order_by(Payment.paid_on.desc(), Payment.serial.desc()).limit(12))).scalars().all()
        live = [c for c in chs if c.status in LIVE]
        out.append({"student_id": str(sid), "name": s.full_name, "admission_no": s.admission_no,
                    "owed": sum(c.balance for c in live), "fine_today": sum(fine_for(c, day) for c in live),
                    "open": [{"id": str(c.id), "number": c.number, "month_name": fs.month_name(c.month), "due_on": c.due_on.isoformat(),
                              "balance": c.balance, "late": day > c.due_on} for c in live],
                    "challans": [{"id": str(c.id), "number": c.number, "month_name": fs.month_name(c.month), "total": c.total, "paid": c.paid,
                                  "status": c.status, "status_label": CS.LABELS[c.status]} for c in chs],
                    "receipts": [{"id": str(p.id), "receipt_no": p.receipt_no, "paid_on": p.paid_on.isoformat(), "total": p.amount + p.fine} for p in pays]})
    return {"children": out}


class MyPrintIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=20)


@router.post("/my/print", summary="A parent prints their child's challan (to pay at the bank)")
async def my_print(body: MyPrintIn, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    kids = await my_children(db, user)
    out = []
    for i in body.ids:
        c = await db.get(Challan, i)
        if c is None or c.student_id not in kids or c.status == CS.CANCELLED:
            raise NotFound("That challan is not there.")
        out.append(await printable(db, c))
    return {"items": out}


# ------------------------------------------------------------------ for the home page
async def home_numbers(db: AsyncSession, user: User) -> dict:
    day = school_today()
    scope = sv.campus_scope(user)

    def scoped(q, col):
        return q.where(col.in_(scope or {uuid.UUID(int=0)})) if scope is not None else q
    paid = Payment.amount + Payment.fine
    today_total: int = (await db.execute(scoped(select(func.coalesce(func.sum(paid), 0)).where(Payment.paid_on == day, Payment.cancelled.is_(False)), Payment.campus_id))).scalar_one()
    month_total: int = (await db.execute(scoped(select(func.coalesce(func.sum(paid), 0)).where(
        Payment.paid_on >= day.replace(day=1), Payment.paid_on <= day, Payment.cancelled.is_(False)), Payment.campus_id))).scalar_one()
    owed: int = (await db.execute(scoped(select(func.coalesce(func.sum(Challan.fees + Challan.arrears - Challan.paid), 0)).where(Challan.status.in_(LIVE)), Challan.campus_id))).scalar_one()
    late: int = (await db.execute(scoped(select(func.count()).select_from(Challan).where(Challan.status.in_(LIVE), Challan.due_on < day), Challan.campus_id))).scalar_one()
    return {"today": int(today_total), "month": int(month_total), "owed": int(owed), "defaulters": int(late), "month_name": fs.month_name(day)}


async def child_fees(db: AsyncSession, student_id: uuid.UUID) -> dict | None:
    day = school_today()
    live = (await db.execute(select(Challan).where(Challan.student_id == student_id, Challan.status.in_(LIVE)))).scalars().all()
    if not live:
        last = (await db.execute(select(Challan).where(Challan.student_id == student_id, Challan.status == CS.PAID).order_by(Challan.month.desc()).limit(1))).scalar_one_or_none()
        return {"owed": 0, "paid_month": fs.month_name(last.month) if last else None} if last else None
    c = max(live, key=lambda x: x.month)
    return {"owed": sum(x.balance for x in live), "due_on": c.due_on.isoformat(), "late": day > c.due_on, "challan_id": str(c.id),
            "fine_today": sum(fine_for(x, day) for x in live)}
