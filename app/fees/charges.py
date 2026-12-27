"""Fines and other charges (11.9), as the owner chose (December 2026): fines for late coming, discipline, a lost ID card,
diary or book, damage; charges for extra classes, trips and events, the board's exam fee, books and uniform, lunch or van
by the day. Given to one student or to many (a class, a section, or the students ticked); each goes on the student's next
challan, or on their open challan at once. Letting one off waits for a school admin (Approvals); a school admin's own
let-off counts at once. The automatic late-payment fine stays as it is (taken at the counter)."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth.models import Role, User
from app.core.db import get_db
from app.core.deps import require
from app.core.errors import NotFound, ValidationFailed
from app.fees import service as fs
from app.fees.challans import LIVE, charge_line, month_of
from app.fees.models import Challan, ChallanLine, ChargeItem, ChargeKind, ChargeStatus as CH, StudentCharge
from app.school.models import Section, Session
from app.students import service as sv
from app.students.models import Status, Student
from app.students.router import today as school_today

router = APIRouter(prefix="/api/v1/fees", tags=["fines and charges"])
office = require(Role.ADMIN, Role.ACCOUNTS)
viewer = require(*sv.STAFF)
admin = require(Role.ADMIN)


def _item_out(i: ChargeItem) -> dict:
    return {"id": str(i.id), "name": i.name, "kind": i.kind, "kind_label": ChargeKind.LABELS[i.kind], "amount": i.amount, "per_day": i.per_day,
            "is_active": i.is_active}


READY = [("Late coming", ChargeKind.FINE, False), ("Discipline", ChargeKind.FINE, False), ("Lost ID card", ChargeKind.FINE, False),
         ("Lost diary", ChargeKind.FINE, False), ("Lost library book", ChargeKind.FINE, False), ("Damage to school property", ChargeKind.FINE, False),
         ("Extra classes", ChargeKind.CHARGE, False), ("Trip or event", ChargeKind.CHARGE, False), ("Board exam fee", ChargeKind.CHARGE, False),
         ("Books", ChargeKind.CHARGE, False), ("Uniform", ChargeKind.CHARGE, False), ("Lunch (by the day)", ChargeKind.CHARGE, True),
         ("Van (by the day)", ChargeKind.CHARGE, True)]


# ------------------------------------------------------------------ the school's list (Fees page: Fines & charges list; fee setup)
@router.get("/charge-items", summary="The school's list of fines and charges, with their usual amounts")
async def items(db: AsyncSession = Depends(get_db), user: User = Depends(viewer)) -> dict:
    if (await db.execute(select(ChargeItem.id).limit(1))).first() is None:          # the first time: the ready-made list (Rs 0 = typed each time)
        for i, (n, k, d) in enumerate(READY):
            db.add(ChargeItem(name=n, kind=k, amount=0, per_day=d, is_active=True, position=i))
        await db.flush()
    rows = (await db.execute(select(ChargeItem).order_by(ChargeItem.kind.desc(), ChargeItem.position, ChargeItem.name))).scalars().all()
    return {"items": [_item_out(i) for i in rows], "kinds": ChargeKind.LABELS, "can_change": Role.ADMIN in user.role_codes}


class ItemIn(BaseModel):
    id: uuid.UUID | None = None
    name: str = Field(min_length=2, max_length=60)
    kind: str
    amount: int = Field(ge=0, le=1_000_000)
    per_day: bool = False
    is_active: bool = True


class ItemsIn(BaseModel):
    items: list[ItemIn] = Field(max_length=100)


@router.put("/charge-items", summary="Save the list of fines and charges (an item left out is turned off, not deleted)")
async def set_items(body: ItemsIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    have = {i.id: i for i in (await db.execute(select(ChargeItem))).scalars()}
    names: set[str] = set()
    sent: set = set()
    for pos, it in enumerate(body.items):
        if it.kind not in ChargeKind.ALL:
            raise ValidationFailed("Choose Fine or Charge.")
        name = sv.clean(it.name)
        if name.lower() in names:
            raise ValidationFailed(f"{name} is in the list twice.")
        names.add(name.lower())
        row = have.get(it.id) if it.id else None
        if row is None:
            row = next((x for x in have.values() if x.name.lower() == name.lower()), None)
        if row is None:
            row = ChargeItem(name=name)
            db.add(row)
        row.name, row.kind, row.amount, row.per_day, row.is_active, row.position = name, it.kind, it.amount, it.per_day, it.is_active, pos
        if row.id:
            sent.add(row.id)
    for i in have.values():
        if i.id not in sent:
            i.is_active = False
    await record(db, "fees.charge_items", actor=user, entity_type="fees", entity_id="charge-items", request=request,
                 summary=f"Fines and charges list saved ({len(body.items)} items)")
    return {"ok": True}


# ------------------------------------------------------------------ giving a fine or a charge
class GiveIn(BaseModel):
    student_ids: list[uuid.UUID] = Field(default_factory=list, max_length=2000)
    section_id: uuid.UUID | None = None           # or every studying student of a section
    class_id: uuid.UUID | None = None             # or of a class
    item_id: uuid.UUID | None = None
    kind: str = ChargeKind.FINE
    name: str = Field(default="", max_length=60)  # when not from the list ("Other…")
    amount: int = Field(gt=0, le=1_000_000)       # for a by-the-day item: a day's amount
    days: int | None = Field(default=None, ge=1, le=31)
    month: str = ""                               # the first month it may go on (yyyy-mm); empty = this month
    note: str = Field(default="", max_length=200)
    batch: str = Field(default="", max_length=80) # what it is for, printed on the challan ("Trip to Murree")
    now: bool = False                             # put it on the student's open challan at once


async def _students(db: AsyncSession, body: GiveIn) -> list[Student]:
    if body.student_ids:
        rows = (await db.execute(select(Student).where(Student.id.in_(body.student_ids)))).scalars().all()
        if len(rows) != len(set(body.student_ids)):
            raise NotFound("A student chosen is not there.")
        return list(rows)
    cur = (await db.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    if cur is None or not (body.section_id or body.class_id):
        raise ValidationFailed("Choose the students, a section or a class.")
    q = select(Student).join(Section, Section.id == Student.section_id).where(Student.status == Status.ACTIVE, Section.session_id == cur.id)
    q = q.where(Student.section_id == body.section_id) if body.section_id else q.where(Section.class_id == body.class_id)
    return list((await db.execute(q.order_by(Student.roll_no))).scalars())


async def _onto_open(db: AsyncSession, x: StudentCharge) -> Challan | None:
    """Put a fine or charge on the student's open challan (the newest one still to pay)."""
    c = (await db.execute(select(Challan).where(Challan.student_id == x.student_id, Challan.status.in_(LIVE))
                          .order_by(Challan.month.desc(), Challan.serial.desc()).limit(1).with_for_update())).scalar_one_or_none()
    if c is None:
        return None
    pos = len((await db.execute(select(ChallanLine.id).where(ChallanLine.challan_id == c.id))).all())
    db.add(ChallanLine(challan_id=c.id, name=charge_line(x), amount=x.amount, position=pos))
    c.fees += x.amount
    x.status, x.challan_id = CH.ON_CHALLAN, c.id
    return c


@router.post("/charges", status_code=201, summary="Give a fine or a charge to one student or many (it goes on their next challan, or the open one now)")
async def give(body: GiveIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    item = await db.get(ChargeItem, body.item_id) if body.item_id else None
    if body.item_id and item is None:
        raise NotFound("That fine or charge is not in the list.")
    kind = item.kind if item else body.kind
    name = item.name if item else sv.clean(body.name)
    if kind not in ChargeKind.ALL or len(name) < 2:
        raise ValidationFailed("Choose the fine or charge, or type what it is for.")
    per_day = bool(item and item.per_day) or body.days is not None
    if per_day and not body.days:
        raise ValidationFailed("Write how many days.")
    total = body.amount * (body.days or 1) if per_day else body.amount
    now = school_today()
    month = month_of(body.month) if body.month else date(now.year, now.month, 1)
    kids = await _students(db, body)
    if not kids:
        raise ValidationFailed("No studying student there.")
    note, batch = sv.clean(body.note), sv.clean(body.batch)
    if kind == ChargeKind.FINE and len(note) < 3 and not (item and item.amount):
        raise ValidationFailed("Write why the fine is given.")
    made, on_open, no_open = [], 0, 0
    for s in kids:
        x = StudentCharge(student_id=s.id, kind=kind, name=name, note=note, amount=total, days=body.days if per_day else None, month=month,
                          status=CH.WAITING, batch=batch, given_by=user.id)
        db.add(x)
        await db.flush()
        if body.now:
            if await _onto_open(db, x):
                on_open += 1
            else:
                no_open += 1
        made.append(str(x.id))
    who = f"{kids[0].admission_no} {kids[0].full_name}" if len(kids) == 1 else f"{len(kids)} students"
    await record(db, "fees.charge", actor=user, entity_type="student" if len(kids) == 1 else "fees", entity_id=str(kids[0].id) if len(kids) == 1 else "charges",
                 request=request, summary=f"{ChargeKind.LABELS[kind]} {name} Rs {total:,} to {who}" + (f" ({batch})" if batch else "") + (f": {note}" if note else ""))
    return {"ids": made, "count": len(made), "amount": total, "on_open_challan": on_open, "no_open_challan": no_open, "month": fs.month_name(month)}


def _out(x: StudentCharge, s: Student | None = None, names: dict | None = None) -> dict:
    return {"id": str(x.id), "kind": x.kind, "kind_label": ChargeKind.LABELS[x.kind], "name": x.name, "note": x.note, "amount": x.amount, "days": x.days,
            "month": x.month.isoformat(), "month_name": fs.month_name(x.month), "status": x.status, "status_label": CH.LABELS[x.status],
            "batch": x.batch, "given_on": x.created_at.date().isoformat() if x.created_at else None, "let_off_reason": x.let_off_reason,
            "decision_note": x.decision_note, "challan_id": str(x.challan_id) if x.challan_id else None,
            "given_by": (names or {}).get(x.given_by, ""), "asked_by": (names or {}).get(x.asked_by, ""),
            **({"student_id": str(s.id), "student": s.full_name, "admission_no": s.admission_no} if s else {})}


async def _names(db: AsyncSession, rows) -> dict:
    ids = {i for x in rows for i in (x.given_by, x.asked_by) if i}
    return {u.id: u.full_name for u in (await db.execute(select(User).where(User.id.in_(ids or {uuid.uuid4()})))).scalars()}


@router.get("/charges", summary="Fines and charges given: waiting, on challans, let off; by a name or admission no.")
async def given(status: str = "", kind: str = "", q: str = "", student_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db),
                user: User = Depends(viewer)) -> dict:
    query = select(StudentCharge, Student).join(Student, Student.id == StudentCharge.student_id)
    if student_id:
        query = query.where(StudentCharge.student_id == student_id)
    if status in CH.LABELS:
        query = query.where(StudentCharge.status == status)
    if kind in ChargeKind.ALL:
        query = query.where(StudentCharge.kind == kind)
    t = sv.clean(q)
    if t:
        query = query.where(or_(Student.full_name.ilike(f"%{t}%"), Student.admission_no.ilike(f"%{t}%"), StudentCharge.name.ilike(f"%{t}%"), StudentCharge.batch.ilike(f"%{t}%")))
    rows = (await db.execute(query.order_by(StudentCharge.created_at.desc()).limit(500))).all()
    names = await _names(db, [x for x, _ in rows])
    waiting = [x for x, _ in rows if x.status == CH.WAITING]
    return {"items": [_out(x, s, names) for x, s in rows], "waiting": len(waiting), "waiting_amount": sum(x.amount for x in waiting),
            "statuses": CH.LABELS, "can_change": bool({Role.ADMIN, Role.ACCOUNTS} & set(user.role_codes)), "approver": Role.ADMIN in user.role_codes}


class WhyIn(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


async def _charge(db: AsyncSession, cid: uuid.UUID) -> StudentCharge:
    x = await db.get(StudentCharge, cid)
    if x is None:
        raise NotFound("That fine or charge is not there.")
    return x


@router.post("/charges/{charge_id}/cancel", summary="Cancel a fine or charge given by mistake (only while it waits for a challan)")
async def cancel(charge_id: uuid.UUID, body: WhyIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    x = await _charge(db, charge_id)
    if x.status != CH.WAITING:
        raise ValidationFailed("Only one still waiting for a challan can be cancelled. One on a challan can be let off (with a school admin's approval).")
    x.status, x.decision_note, x.decided_by = CH.CANCELLED, sv.clean(body.reason), user.id
    await record(db, "fees.charge_cancel", actor=user, entity_type="student", entity_id=str(x.student_id), request=request,
                 summary=f"{x.name} Rs {x.amount:,} cancelled: {x.decision_note}")
    return {"ok": True}


async def let_off_now(db: AsyncSession, x: StudentCharge) -> None:
    """Let it off: off the challan it is on (a minus line), or simply not billed if still waiting."""
    if x.challan_id and x.status in (CH.ON_CHALLAN, CH.ASKED):
        c = await db.get(Challan, x.challan_id)
        if c is not None and c.status in LIVE:
            if c.balance < x.amount:
                raise ValidationFailed(f"Challan {c.number} has only Rs {c.balance:,} left to pay; the rest was paid. Refund it instead.")
            pos = len((await db.execute(select(ChallanLine.id).where(ChallanLine.challan_id == c.id))).all())
            db.add(ChallanLine(challan_id=c.id, name=f"Let off: {x.name}"[:80], amount=-x.amount, position=pos))
            c.fees -= x.amount
        elif c is not None:
            raise ValidationFailed(f"Challan {c.number} is paid or closed already; refund it instead.")
    x.status = CH.LET_OFF


@router.post("/charges/{charge_id}/let-off", summary="Let a fine or charge off: asked for approval (a school admin's own let-off counts at once)")
async def let_off(charge_id: uuid.UUID, body: WhyIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    x = await _charge(db, charge_id)
    if x.status not in (CH.WAITING, CH.ON_CHALLAN):
        raise ValidationFailed("This one cannot be let off now.")
    x.let_off_reason, x.asked_by = sv.clean(body.reason), user.id
    if Role.ADMIN in user.base_role_codes:
        await let_off_now(db, x)
        x.decided_by, x.decision_note = user.id, "Let off by a school admin"
        result = "let off"
    else:
        x.status = CH.ASKED
        result = "asked"
    await record(db, "fees.charge_let_off", actor=user, entity_type="student", entity_id=str(x.student_id), request=request,
                 summary=f"{x.name} Rs {x.amount:,}: " + ("let off" if result == "let off" else "let-off asked") + f" ({x.let_off_reason})")
    return {"result": result}


# ------------------------------------------------------------------ Approvals (school admins)
@router.get("/approvals", summary="Money waiting for a school admin: refunds, and fines and charges asked to be let off")
async def approvals(db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    rows = (await db.execute(select(StudentCharge, Student).join(Student, Student.id == StudentCharge.student_id)
                             .where(StudentCharge.status == CH.ASKED).order_by(StudentCharge.updated_at))).all()
    names = await _names(db, [x for x, _ in rows])
    from app.fees.refunds import waiting_refunds

    refunds = await waiting_refunds(db)
    items = [{**_out(x, s, names), "type": "let_off"} for x, s in rows] + refunds
    return {"items": items, "count": len(items)}


class DecideIn(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=200)


@router.post("/approvals/charges/{charge_id}", summary="Approve or turn down letting a fine or charge off")
async def decide(charge_id: uuid.UUID, body: DecideIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    x = await _charge(db, charge_id)
    if x.status != CH.ASKED:
        raise ValidationFailed("This one is not waiting for approval.")
    note = sv.clean(body.note)
    if not body.approve and len(note) < 3:
        raise ValidationFailed("Write why it is turned down.")
    if body.approve:
        await let_off_now(db, x)
    else:
        x.status = CH.ON_CHALLAN if x.challan_id else CH.WAITING
    x.decided_by, x.decision_note = user.id, note or "Approved"
    x.updated_at = datetime.now(timezone.utc)
    await record(db, "fees.approval", actor=user, entity_type="student", entity_id=str(x.student_id), request=request,
                 summary=f"Let-off of {x.name} Rs {x.amount:,} " + ("approved" if body.approve else f"turned down: {note}"))
    return {"status": x.status}
