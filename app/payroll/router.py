"""Payroll (Phase 5b): salaries, advances, the month's pay sheet and pay slips. School admins and accounts."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth.models import Role, User
from app.core.db import get_db
from app.core.deps import ready_user, require
from app.core.errors import NotAllowed, NotFound, ValidationFailed
from app.payroll.models import Advance, Allowance, PayBy, PayRun, PaySlip, RunState, SalaryTerms
from app.payroll.service import build, fund_amount, month_range, recount, recovered
from app.staff.router import _person, _staff
from app.students import service as sv
from app.students.router import today as school_today

router = APIRouter(prefix="/api/v1/payroll", tags=["payroll"])
PAY = (Role.ADMIN, Role.ACCOUNTS)


def _money(n: int) -> str:
    return f"Rs {n:,}"


# ------------------------------------------------------------------ salaries
@router.get("/salaries", summary="Everyone's salary: basic, allowances, deductions that repeat each month")
async def salaries(db: AsyncSession = Depends(get_db), user: User = Depends(require(*PAY))) -> dict:
    terms = {t.user_id: t for t in (await db.execute(select(SalaryTerms))).scalars()}
    allow: dict = {}
    for a in (await db.execute(select(Allowance).order_by(Allowance.position, Allowance.name))).scalars():
        allow.setdefault(a.user_id, []).append(a)
    out = []
    for u, p in await _staff(db, include_left=False):
        t = terms.get(u.id)
        al = allow.get(u.id, [])
        basic = t.basic if t else 0
        out.append({"id": str(u.id), "code": u.username, "name": u.full_name, "designation": p.designation if p else "",
                    "basic": basic, "allowances": sum(a.amount for a in al), "gross": basic + sum(a.amount for a in al),
                    "tax": t.tax if t else 0, "fund": fund_amount(t) if t else 0, "pay_by": t.pay_by if t else PayBy.CASH, "set": bool(t and t.basic)})
    return {"items": out, "total_gross": sum(x["gross"] for x in out), "pay_by": PayBy.LABELS}


@router.get("/salaries/{uid}", summary="One person's salary")
async def salary_one(uid: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require(*PAY))) -> dict:
    u, p = await _person(db, uid, user)
    t = await db.get(SalaryTerms, uid)
    al = (await db.execute(select(Allowance).where(Allowance.user_id == uid).order_by(Allowance.position, Allowance.name))).scalars().all()
    return {"id": str(u.id), "code": u.username, "name": u.full_name, "designation": p.designation if p else "",
            "basic": t.basic if t else 0, "tax": t.tax if t else 0, "fund_name": t.fund_name if t else "EOBI",
            "fund_percent": t.fund_percent if t else False, "fund_value": float(t.fund_value) if t else 0,
            "pay_by": t.pay_by if t else PayBy.CASH, "bank_account": t.bank_account if t else "",
            "allowances": [{"name": a.name, "amount": a.amount} for a in al], "pay_by_options": PayBy.LABELS}


class AllowanceIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    amount: int = Field(gt=0, le=10_000_000)


class SalaryIn(BaseModel):
    basic: int = Field(ge=0, le=10_000_000)
    allowances: list[AllowanceIn] = Field(default_factory=list, max_length=20)
    tax: int = Field(default=0, ge=0, le=10_000_000)
    fund_name: str = Field(default="EOBI", max_length=40)
    fund_percent: bool = False
    fund_value: float = Field(default=0, ge=0, le=10_000_000)
    pay_by: str = PayBy.CASH
    bank_account: str = Field(default="", max_length=60)


@router.put("/salaries/{uid}", summary="Set one person's salary")
async def salary_set(uid: uuid.UUID, body: SalaryIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require(*PAY))) -> dict:
    u, _ = await _person(db, uid, user)
    if body.pay_by not in PayBy.ALL:
        raise ValidationFailed("Choose how they are paid.")
    if body.fund_percent and body.fund_value > 100:
        raise ValidationFailed("The fund is at most 100% of the basic.")
    if body.pay_by == PayBy.BANK and not body.bank_account.strip():
        raise ValidationFailed("Type the bank account for a bank transfer.")
    names = [sv.clean(a.name) for a in body.allowances]
    if len(set(n.lower() for n in names)) != len(names):
        raise ValidationFailed("Two allowances have the same name.")
    t = await db.get(SalaryTerms, uid)
    before = (t.basic if t else 0)
    if t is None:
        t = SalaryTerms(user_id=uid)
        db.add(t)
    t.basic, t.tax, t.fund_name, t.fund_percent, t.fund_value = body.basic, body.tax, sv.clean(body.fund_name) or "EOBI", body.fund_percent, body.fund_value
    t.pay_by, t.bank_account = body.pay_by, sv.clean(body.bank_account)
    for a in (await db.execute(select(Allowance).where(Allowance.user_id == uid))).scalars():
        await db.delete(a)
    await db.flush()
    for i, (ai, n) in enumerate(zip(body.allowances, names)):
        db.add(Allowance(user_id=uid, name=n, amount=ai.amount, position=i))
    gross = body.basic + sum(a.amount for a in body.allowances)
    await record(db, "payroll.salary", actor=user, entity_type="user", entity_id=str(uid), request=request,
                 summary=f"Salary of {u.full_name}: basic {_money(body.basic)}, gross {_money(gross)}" + (f" (basic was {_money(before)})" if before != body.basic else ""))
    return {"ok": True, "gross": gross}


# ------------------------------------------------------------------ advances
@router.get("/advances", summary="Advances given, and what is left to recover")
async def advances(db: AsyncSession = Depends(get_db), user: User = Depends(require(*PAY))) -> dict:
    done = await recovered(db)
    rows = (await db.execute(select(Advance, User).join(User, User.id == Advance.user_id).order_by(Advance.given_on.desc()))).all()
    out = []
    for a, u in rows:
        back = done.get(str(a.id), 0)
        out.append({"id": str(a.id), "user_id": str(u.id), "name": u.full_name, "code": u.username, "amount": a.amount, "instalment": a.instalment,
                    "given_on": a.given_on.isoformat(), "note": a.note, "recovered": back, "left": a.amount - back, "can_remove": back == 0})
    return {"items": out, "outstanding": sum(x["left"] for x in out)}


class AdvanceIn(BaseModel):
    user_id: uuid.UUID
    amount: int = Field(gt=0, le=10_000_000)
    instalment: int = Field(gt=0, le=10_000_000)
    given_on: date
    note: str = Field(default="", max_length=200)


@router.post("/advances", summary="Give an advance")
async def advance_add(body: AdvanceIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require(*PAY))) -> dict:
    u, _ = await _person(db, body.user_id, user)
    if body.instalment > body.amount:
        raise ValidationFailed("The monthly instalment is more than the advance.")
    if body.given_on > school_today():
        raise ValidationFailed("That day has not come yet.")
    a = Advance(user_id=u.id, amount=body.amount, instalment=body.instalment, given_on=body.given_on, note=sv.clean(body.note), given_by=user.id)
    db.add(a)
    await db.flush()
    await record(db, "payroll.advance", actor=user, entity_type="advance", entity_id=str(a.id), request=request,
                 summary=f"Advance to {u.full_name}: {_money(body.amount)}, {_money(body.instalment)} a month")
    return {"id": str(a.id)}


@router.delete("/advances/{aid}", summary="Remove an advance given by mistake (nothing recovered yet)")
async def advance_remove(aid: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require(*PAY))) -> dict:
    a = await db.get(Advance, aid)
    if a is None:
        raise NotFound("No such advance.")
    if (await recovered(db)).get(str(a.id)):
        raise ValidationFailed("Part of this advance has been recovered; it cannot be removed.")
    drafts = (await db.execute(select(PaySlip).join(PayRun, PayRun.id == PaySlip.run_id).where(PayRun.state == RunState.DRAFT))).scalars().all()
    if any(str(a.id) in (s.advance_parts or {}) for s in drafts):
        raise ValidationFailed("This month's draft pay sheet recovers it. Work the draft out again after removing, or remove it from there first.")
    u = await db.get(User, a.user_id)
    await db.delete(a)
    await record(db, "payroll.advance", actor=user, entity_type="advance", entity_id=str(aid), request=request,
                 summary=f"Advance removed: {u.full_name if u else ''} {_money(a.amount)}")
    return {"ok": True}


# ------------------------------------------------------------------ the month's pay sheet
def _run_out(r: PayRun, slips: list[PaySlip]) -> dict:
    return {"id": str(r.id), "month": r.month, "state": r.state, "slips": len(slips), "gross": sum(s.gross for s in slips),
            "net": sum(s.net for s in slips), "paid": sum(1 for s in slips if s.paid_on), "final_at": r.final_at.isoformat() if r.final_at else None}


@router.get("/runs", summary="Every month's pay sheet")
async def runs(db: AsyncSession = Depends(get_db), user: User = Depends(require(*PAY))) -> dict:
    rs = (await db.execute(select(PayRun).order_by(PayRun.month.desc()))).scalars().all()
    slips: dict = {}
    for s in (await db.execute(select(PaySlip))).scalars():
        slips.setdefault(s.run_id, []).append(s)
    have = {r.month for r in rs}
    t = school_today()
    nxt = f"{t.year}-{t.month:02d}"
    return {"items": [_run_out(r, slips.get(r.id, [])) for r in rs], "next_month": None if nxt in have else nxt,
            "draft_open": any(r.state == RunState.DRAFT for r in rs)}


class RunIn(BaseModel):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")


@router.post("/runs", summary="Make a month's pay sheet (a draft, worked out from salaries and staff attendance)")
async def run_add(body: RunIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require(*PAY))) -> dict:
    start, _ = month_range(body.month)
    if start > school_today():
        raise ValidationFailed("That month has not started yet.")
    if (await db.execute(select(PayRun.id).where(PayRun.month == body.month))).first():
        raise ValidationFailed("That month's pay sheet is already made.")
    if (await db.execute(select(PayRun.id).where(PayRun.state == RunState.DRAFT))).first():
        raise ValidationFailed("Finish the draft pay sheet first: one month at a time, so advances are recovered in order.")
    if (await db.execute(select(PayRun.id).where(PayRun.month > body.month))).first():
        raise ValidationFailed("A later month's pay sheet is already made.")
    r = PayRun(month=body.month, state=RunState.DRAFT, made_by=user.id)
    db.add(r)
    await db.flush()
    res = await build(db, r)
    await record(db, "payroll.run", actor=user, entity_type="pay_run", entity_id=str(r.id), request=request,
                 summary=f"Pay sheet {body.month} made: {res['slips']} slips")
    return {"id": str(r.id), **res}


async def _run(db: AsyncSession, rid: uuid.UUID) -> PayRun:
    r = await db.get(PayRun, rid)
    if r is None:
        raise NotFound("No such pay sheet.")
    return r


def _slip_out(s: PaySlip) -> dict:
    return {"id": str(s.id), "user_id": str(s.user_id), "name": s.name, "code": s.code, "designation": s.designation, "basic": s.basic,
            "allowances": s.allowances, "gross": s.gross, "days_in_month": s.days_in_month, "days_employed": s.days_employed,
            "absent": s.absent, "late": s.late, "leave": s.leave, "unpaid_leave": s.unpaid_leave, "cut_days": s.cut_days,
            "joining_cut": s.joining_cut, "absence_cut": s.absence_cut, "tax": s.tax, "fund_name": s.fund_name, "fund": s.fund,
            "advance_cut": s.advance_cut, "others": s.others, "net": s.net, "pay_by": s.pay_by, "pay_by_label": PayBy.LABELS.get(s.pay_by, s.pay_by),
            "bank_account": s.bank_account, "note": s.note, "paid_on": s.paid_on.isoformat() if s.paid_on else None,
            "deductions": s.joining_cut + s.absence_cut + s.tax + s.fund + s.advance_cut + sum(int(o.get("amount") or 0) for o in s.others or [])}


@router.get("/runs/{rid}", summary="One month's pay sheet, slip by slip")
async def run_one(rid: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require(*PAY))) -> dict:
    r = await _run(db, rid)
    slips = (await db.execute(select(PaySlip).where(PaySlip.run_id == r.id).order_by(PaySlip.name))).scalars().all()
    terms = {t.user_id for t in (await db.execute(select(SalaryTerms).where(SalaryTerms.basic > 0))).scalars()}
    start, end = month_range(r.month)
    missing = [u.full_name for u, p in await _staff(db, include_left=False) if u.id not in terms
               and (p is None or ((p.joined_on is None or p.joined_on <= end) and (p.left_on is None or p.left_on >= start)))]
    return {**_run_out(r, list(slips)), "items": [_slip_out(s) for s in slips], "no_salary": missing,
            "totals": {k: sum(getattr(s, k) for s in slips) for k in ("gross", "joining_cut", "absence_cut", "tax", "fund", "advance_cut", "net")},
            "can_reopen": Role.ADMIN in user.role_codes and r.state == RunState.FINAL and not any(s.paid_on for s in slips)}


@router.post("/runs/{rid}/again", summary="Work a draft pay sheet out again (after attendance or salaries changed)")
async def run_again(rid: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require(*PAY))) -> dict:
    r = await _run(db, rid)
    if r.state != RunState.DRAFT:
        raise ValidationFailed("This pay sheet is final.")
    res = await build(db, r)
    await record(db, "payroll.run", actor=user, entity_type="pay_run", entity_id=str(r.id), request=request, summary=f"Pay sheet {r.month} worked out again")
    return res


class OtherIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    amount: int = Field(gt=0, le=10_000_000)


class SlipIn(BaseModel):
    others: list[OtherIn] = Field(default_factory=list, max_length=10)
    note: str = Field(default="", max_length=200)


async def _slip(db: AsyncSession, sid: uuid.UUID) -> tuple[PaySlip, PayRun]:
    s = await db.get(PaySlip, sid)
    if s is None:
        raise NotFound("No such pay slip.")
    r = await db.get(PayRun, s.run_id)
    assert r is not None
    return s, r


@router.put("/slips/{sid}", summary="A draft slip's other deductions (typed this month) and note")
async def slip_change(sid: uuid.UUID, body: SlipIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require(*PAY))) -> dict:
    s, r = await _slip(db, sid)
    if r.state != RunState.DRAFT:
        raise ValidationFailed("This pay sheet is final.")
    others: list[dict] = [{"name": sv.clean(o.name), "amount": o.amount} for o in body.others]
    total = sum(int(o["amount"]) for o in others)
    if s.gross - s.joining_cut - s.absence_cut - s.tax - s.fund - s.advance_cut - total < 0:
        raise ValidationFailed(f"That would leave {s.name} with less than nothing this month.")
    s.others, s.note = others, sv.clean(body.note)
    recount(s)
    await record(db, "payroll.slip", actor=user, entity_type="pay_slip", entity_id=str(s.id), request=request,
                 summary=f"Pay slip {r.month} of {s.name}: other deductions {_money(total)}, net {_money(s.net)}")
    return _slip_out(s)


@router.post("/runs/{rid}/final", summary="Make the month final: slips are locked, advances count as recovered, staff can see their slips")
async def run_final(rid: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require(*PAY))) -> dict:
    r = await _run(db, rid)
    if r.state != RunState.DRAFT:
        raise ValidationFailed("This pay sheet is already final.")
    res = await build(db, r)                                             # never finalise stale numbers
    await db.flush()
    r.state, r.final_by, r.final_at = RunState.FINAL, user.id, datetime.now(timezone.utc)
    slips = (await db.execute(select(PaySlip).where(PaySlip.run_id == r.id))).scalars().all()
    await record(db, "payroll.final", actor=user, entity_type="pay_run", entity_id=str(r.id), request=request,
                 summary=f"Pay sheet {r.month} final: {len(slips)} slips, net {_money(sum(s.net for s in slips))}")
    return {"ok": True, **res}


@router.post("/runs/{rid}/reopen", summary="Open a final month again (school admins; only before anyone is paid)")
async def run_reopen(rid: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require(Role.ADMIN))) -> dict:
    r = await _run(db, rid)
    if r.state != RunState.FINAL:
        raise ValidationFailed("This pay sheet is not final.")
    if (await db.execute(select(PayRun.id).where(PayRun.month > r.month))).first():
        raise ValidationFailed("A later month's pay sheet is made; open that one again first.")
    if (await db.execute(select(PaySlip.id).where(PaySlip.run_id == r.id, PaySlip.paid_on.is_not(None)))).first():
        raise ValidationFailed("Someone has been paid from this pay sheet. Undo those payments first.")
    r.state, r.final_by, r.final_at = RunState.DRAFT, None, None
    await record(db, "payroll.reopen", actor=user, entity_type="pay_run", entity_id=str(r.id), request=request, summary=f"Pay sheet {r.month} opened again")
    return {"ok": True}


@router.delete("/runs/{rid}", summary="Remove a draft pay sheet")
async def run_remove(rid: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require(*PAY))) -> dict:
    r = await _run(db, rid)
    if r.state != RunState.DRAFT:
        raise ValidationFailed("A final pay sheet cannot be removed.")
    await db.delete(r)
    await record(db, "payroll.run", actor=user, entity_type="pay_run", entity_id=str(rid), request=request, summary=f"Draft pay sheet {r.month} removed")
    return {"ok": True}


class PaidIn(BaseModel):
    paid_on: date | None = None                      # empty: not paid (undo)


@router.post("/slips/{sid}/paid", summary="Record that a final slip was paid (or undo it)")
async def slip_paid(sid: uuid.UUID, body: PaidIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require(*PAY))) -> dict:
    s, r = await _slip(db, sid)
    if r.state != RunState.FINAL:
        raise ValidationFailed("Make the pay sheet final first.")
    if body.paid_on and body.paid_on > school_today():
        raise ValidationFailed("That day has not come yet.")
    s.paid_on, s.paid_by = body.paid_on, user.id if body.paid_on else None
    await record(db, "payroll.paid", actor=user, entity_type="pay_slip", entity_id=str(s.id), request=request,
                 summary=f"Pay slip {r.month} of {s.name}: " + (f"paid {_money(s.net)} on {body.paid_on:%d/%m/%Y}" if body.paid_on else "payment undone"))
    return {"ok": True}


# ------------------------------------------------------------------ slips to print, and my own
@router.get("/slips/{sid}", summary="One pay slip (the office; or the person themselves once the month is final)")
async def slip_one(sid: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    s, r = await _slip(db, sid)
    office = bool(set(PAY) & set(user.role_codes))
    if not office and not (s.user_id == user.id and r.state == RunState.FINAL):
        raise NotAllowed("You don't have access to this.")
    return {**_slip_out(s), "month": r.month, "state": r.state}


@router.get("/runs/{rid}/slips", summary="Every slip of a month, to print")
async def run_slips(rid: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require(*PAY))) -> dict:
    r = await _run(db, rid)
    slips = (await db.execute(select(PaySlip).where(PaySlip.run_id == r.id).order_by(PaySlip.name))).scalars().all()
    return {"month": r.month, "state": r.state, "items": [_slip_out(s) for s in slips]}


@router.get("-mine", summary="My pay slips (final months)")
async def my_slips(db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    rows = (await db.execute(select(PaySlip, PayRun).join(PayRun, PayRun.id == PaySlip.run_id)
                             .where(PaySlip.user_id == user.id, PayRun.state == RunState.FINAL).order_by(PayRun.month.desc()))).all()
    return {"items": [{"id": str(s.id), "month": r.month, "gross": s.gross, "net": s.net, "paid_on": s.paid_on.isoformat() if s.paid_on else None} for s, r in rows]}
