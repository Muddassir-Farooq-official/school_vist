"""Refunds, credit and previous dues (11.10), as the owner chose (December 2026).

Refunds: paid twice / overpaid, the admission cancelled (part of the admission fee), the security deposit when a student
leaves. Each is paid back (cash or bank) or kept as credit that comes off the next challan. Every refund waits for a
school admin (Approvals); a school admin's own counts at once.
Previous dues: money owed from before the portal, brought in once (pasted from the old register); it goes on the next
challan as "Previous dues"."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth.models import Role, User
from app.core.db import get_db
from app.core.deps import require
from app.core.errors import NotFound, ValidationFailed
from app.fees import service as fs
from app.fees.models import (Challan, ChallanKind, ChallanLine, ChallanStatus as CS, ChargeKind, ChargeStatus as CH, Credit, FeeHead,
                             Refund, RefundKind as RK, RefundStatus as RS, StudentCharge)
from app.students import service as sv
from app.students.models import Status, Student
from app.students.router import today as school_today

router = APIRouter(prefix="/api/v1/fees", tags=["refunds and previous dues"])
office = require(Role.ADMIN, Role.ACCOUNTS)
viewer = require(*sv.STAFF)
admin = require(Role.ADMIN)
HOW = {"CASH": "Cash back", "BANK": "Bank transfer back", "CREDIT": "Credit on the next challan"}


async def credit_of(db: AsyncSession, student_id: uuid.UUID) -> int:
    return int((await db.execute(select(func.coalesce(func.sum(Credit.amount), 0)).where(Credit.student_id == student_id))).scalar_one())


async def _paid_on_admission(db: AsyncSession, s: Student) -> int:
    c = (await db.execute(select(Challan).where(Challan.student_id == s.id, Challan.kind == ChallanKind.ADMISSION, Challan.status != CS.CANCELLED))).scalars().first()
    return c.paid if c else 0


async def _deposit_paid(db: AsyncSession, s: Student) -> int:
    """The security deposit the family paid: lines of a refundable kind of fee on challans that were paid."""
    names = [h.name for h in (await db.execute(select(FeeHead).where(FeeHead.refundable))).scalars()]
    if not names:
        return 0
    total = (await db.execute(select(func.coalesce(func.sum(ChallanLine.amount), 0)).join(Challan, Challan.id == ChallanLine.challan_id)
                              .where(Challan.student_id == s.id, Challan.status.in_((CS.PAID, CS.CARRIED, CS.PART)), ChallanLine.name.in_(names)))).scalar_one()
    back = (await db.execute(select(func.coalesce(func.sum(Refund.amount), 0)).where(Refund.student_id == s.id, Refund.kind == RK.DEPOSIT,
                                                                                    Refund.status.in_((RS.PAID, RS.CREDITED, RS.ASKED))))).scalar_one()
    return max(int(total) - int(back), 0)


@router.get("/refunds/suggest", summary="What could be given back to a student: admission fee paid, deposit paid, credit they have")
async def suggest(student_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(viewer)) -> dict:
    s = await db.get(Student, student_id)
    if s is None:
        raise NotFound("That student is not there.")
    return {"admission_paid": await _paid_on_admission(db, s), "deposit": await _deposit_paid(db, s), "credit": await credit_of(db, s.id),
            "studying": s.status == Status.ACTIVE}


class RefundIn(BaseModel):
    student_id: uuid.UUID
    kind: str
    amount: int = Field(gt=0, le=10_000_000)
    how: str
    reference: str = Field(default="", max_length=60)
    reason: str = Field(min_length=3, max_length=200)


async def _apply(db: AsyncSession, r: Refund) -> None:
    if r.how == "CREDIT":
        r.status = RS.CREDITED
        db.add(Credit(student_id=r.student_id, amount=r.amount, refund_id=r.id, note=f"{RK.LABELS[r.kind]}: {r.reason}"[:200]))
    else:
        r.status, r.paid_on = RS.PAID, school_today()


@router.post("/refunds", status_code=201, summary="Ask for a refund (a school admin's own counts at once)")
async def ask(body: RefundIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    if body.kind not in RK.ALL or body.how not in HOW:
        raise ValidationFailed("Choose what the refund is for and how it is given back.")
    s = await db.get(Student, body.student_id)
    if s is None:
        raise NotFound("That student is not there.")
    if body.how == "CREDIT" and s.status != Status.ACTIVE:
        raise ValidationFailed("The student is not studying now, so there is no next challan: give it back in cash or by bank.")
    if body.kind == RK.ADMISSION:
        paid = await _paid_on_admission(db, s)
        if body.amount > paid:
            raise ValidationFailed(f"Only Rs {paid:,} was paid on the admission challan.")
    if body.kind == RK.DEPOSIT:
        dep = await _deposit_paid(db, s)
        if dep and body.amount > dep:
            raise ValidationFailed(f"The security deposit still to give back is Rs {dep:,}.")
    r = Refund(student_id=s.id, kind=body.kind, amount=body.amount, how=body.how, reference=sv.clean(body.reference), reason=sv.clean(body.reason),
               status=RS.ASKED, asked_by=user.id)
    db.add(r)
    await db.flush()
    if Role.ADMIN in user.base_role_codes:
        await _apply(db, r)
        r.decided_by, r.decision_note = user.id, "Given by a school admin"
    await record(db, "fees.refund", actor=user, entity_type="student", entity_id=str(s.id), request=request,
                 summary=f"Refund Rs {r.amount:,} to {s.admission_no} {s.full_name} ({RK.LABELS[r.kind]}, {HOW[r.how]}): " + ("given" if r.status != RS.ASKED else "asked") + f". {r.reason}")
    return {"id": str(r.id), "status": r.status, "status_label": RS.LABELS[r.status]}


def _out(r: Refund, s: Student, names: dict) -> dict:
    return {"id": str(r.id), "student_id": str(s.id), "student": s.full_name, "admission_no": s.admission_no, "kind": r.kind, "kind_label": RK.LABELS[r.kind],
            "amount": r.amount, "how": r.how, "how_label": HOW[r.how], "reference": r.reference, "reason": r.reason, "status": r.status,
            "status_label": RS.LABELS[r.status], "asked_on": r.created_at.date().isoformat() if r.created_at else None, "paid_on": r.paid_on.isoformat() if r.paid_on else None,
            "asked_by": names.get(r.asked_by, ""), "decided_by": names.get(r.decided_by, ""), "decision_note": r.decision_note}


async def _names(db: AsyncSession, rows) -> dict:
    ids = {i for r in rows for i in (r.asked_by, r.decided_by) if i}
    return {u.id: u.full_name for u in (await db.execute(select(User).where(User.id.in_(ids or {uuid.uuid4()})))).scalars()}


@router.get("/refunds", summary="Refunds: waiting, paid back, kept as credit, turned down")
async def refunds(status: str = "", student_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(viewer)) -> dict:
    q = select(Refund, Student).join(Student, Student.id == Refund.student_id)
    if status in RS.LABELS:
        q = q.where(Refund.status == status)
    if student_id:
        q = q.where(Refund.student_id == student_id)
    rows = (await db.execute(q.order_by(Refund.created_at.desc()).limit(300))).all()
    names = await _names(db, [r for r, _ in rows])
    return {"items": [_out(r, s, names) for r, s in rows], "kinds": RK.LABELS, "how": HOW, "statuses": RS.LABELS,
            "can_change": bool({Role.ADMIN, Role.ACCOUNTS} & set(user.role_codes)), "approver": Role.ADMIN in user.role_codes}


class DecideIn(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=200)


@router.post("/approvals/refunds/{refund_id}", summary="Approve or turn down a refund")
async def decide(refund_id: uuid.UUID, body: DecideIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(admin)) -> dict:
    r = await db.get(Refund, refund_id)
    if r is None or r.status != RS.ASKED:
        raise NotFound("That refund is not waiting for approval.")
    note = sv.clean(body.note)
    if not body.approve and len(note) < 3:
        raise ValidationFailed("Write why it is turned down.")
    if body.approve:
        await _apply(db, r)
    else:
        r.status = RS.TURNED_DOWN
    r.decided_by, r.decision_note = user.id, note or "Approved"
    s = await db.get(Student, r.student_id)
    await record(db, "fees.approval", actor=user, entity_type="student", entity_id=str(r.student_id), request=request,
                 summary=f"Refund Rs {r.amount:,} to {s.admission_no if s else ''} " + ("approved" if body.approve else f"turned down: {note}"))
    return {"status": r.status}


async def waiting_refunds(db: AsyncSession) -> list[dict]:
    rows = (await db.execute(select(Refund, Student).join(Student, Student.id == Refund.student_id).where(Refund.status == RS.ASKED).order_by(Refund.created_at))).all()
    names = await _names(db, [r for r, _ in rows])
    return [{**_out(r, s, names), "type": "refund"} for r, s in rows]


# ------------------------------------------------------------------ previous dues
class DueRow(BaseModel):
    admission_no: str = Field(max_length=40)
    amount: int = Field(gt=0, le=10_000_000)
    note: str = Field(default="", max_length=200)


class DuesIn(BaseModel):
    rows: list[DueRow] = Field(min_length=1, max_length=3000)
    check_only: bool = False            # look the rows over first


@router.post("/previous-dues", summary="Bring in dues from before the portal (admission no., amount, note); they go on the next challan")
async def bring_in(body: DuesIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    nos = [sv.clean(r.admission_no).upper() for r in body.rows]
    kids = {s.admission_no.upper(): s for s in (await db.execute(select(Student).where(func.upper(Student.admission_no).in_(nos)))).scalars()}
    had = set((await db.execute(select(StudentCharge.student_id).where(StudentCharge.kind == ChargeKind.DUES, StudentCharge.status != CH.CANCELLED))).scalars())
    unknown, twice, already, ok = [], [], [], []
    seen: set[str] = set()
    for r, no in zip(body.rows, nos):
        s = kids.get(no)
        if s is None:
            unknown.append(no)
        elif no in seen:
            twice.append(no)
        elif s.id in had:
            already.append(no)
        else:
            ok.append((s, r))
        seen.add(no)
    out = {"ready": len(ok), "amount": sum(r.amount for _, r in ok), "unknown": unknown[:100], "twice": twice[:100], "already": already[:100]}
    if body.check_only or not ok:
        return {**out, "saved": 0}
    now = school_today()
    month = now.replace(day=1)
    for s, r in ok:
        db.add(StudentCharge(student_id=s.id, kind=ChargeKind.DUES, name="Previous dues", note=sv.clean(r.note) or "Brought in from before the portal",
                             amount=r.amount, month=month, status=CH.WAITING, given_by=user.id))
    await record(db, "fees.previous_dues", actor=user, entity_type="fees", entity_id="previous-dues", request=request,
                 summary=f"Previous dues brought in for {len(ok)} students: Rs {out['amount']:,} (on the {fs.month_name(month)} challan)")
    return {**out, "saved": len(ok)}


@router.get("/previous-dues", summary="Previous dues brought in, and whether they are on a challan yet")
async def dues(db: AsyncSession = Depends(get_db), user: User = Depends(viewer)) -> dict:
    rows = (await db.execute(select(StudentCharge, Student).join(Student, Student.id == StudentCharge.student_id)
                             .where(StudentCharge.kind == ChargeKind.DUES).order_by(StudentCharge.created_at.desc()).limit(1000))).all()
    live = [x for x, _ in rows if x.status != CH.CANCELLED]
    return {"items": [{"id": str(x.id), "student_id": str(s.id), "student": s.full_name, "admission_no": s.admission_no, "amount": x.amount, "note": x.note,
                       "status": x.status, "status_label": CH.LABELS[x.status], "on": x.created_at.date().isoformat() if x.created_at else None} for x, s in rows],
            "total": sum(x.amount for x in live), "waiting": sum(x.amount for x in live if x.status == CH.WAITING)}


async def paid_out(db: AsyncSession, start, end) -> list[Refund]:
    """Refunds given back in cash or by bank between two days (the cash book shows them as money out)."""
    return list((await db.execute(select(Refund).where(Refund.status == RS.PAID, Refund.paid_on >= start, Refund.paid_on <= end))).scalars())

