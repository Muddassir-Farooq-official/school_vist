"""Working out a month's pay slips. See app/payroll/models.py for the owner's decisions."""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.payroll.models import Advance, Allowance, PayRun, PaySlip, RunState, SalaryTerms
from app.staff.models import LATES_PER_DAY, StaffProfile
from app.staff.router import _month, _staff, counts, leave_split

DAYS_FOR_PAY = 30                      # an unpaid day cuts gross / 30, whatever the month's length (owner's decision)


def month_range(month: str) -> tuple[date, date]:
    return _month(month)


async def recovered(db: AsyncSession, *, before_run: uuid.UUID | None = None) -> dict:
    """{advance id: amount recovered so far} from final pay slips (leaving out one run)."""
    q = select(PaySlip.advance_parts).join(PayRun, PayRun.id == PaySlip.run_id).where(PayRun.state == RunState.FINAL)
    if before_run is not None:
        q = q.where(PayRun.id != before_run)
    out: dict = {}
    row: dict[str, int]
    for row in (await db.execute(q)).scalars():
        key: str
        for key in list(row or ()):
            out[key] = out.get(key, 0) + int(row[key])
    return out


def fund_amount(t: SalaryTerms) -> int:
    v = float(t.fund_value or 0)
    return round(t.basic * v / 100) if t.fund_percent else round(v)


def _others_total(others: list) -> int:
    return sum(int(o.get("amount") or 0) for o in others or [])


async def work_out(db: AsyncSession, run: PayRun, u: User, p: StaffProfile | None, t: SalaryTerms, allowances: list[Allowance],
                   advances: list[Advance], done: dict, slip: PaySlip | None) -> PaySlip:
    """The person's slip for the run's month (a new one, or the draft one worked out again; typed deductions kept)."""
    start, end = month_range(run.month)
    dim = (end - start).days + 1
    first = max(start, p.joined_on) if p and p.joined_on else start
    last = min(end, p.left_on) if p and p.left_on else end
    employed = max((last - first).days + 1, 0)
    allow: list[dict] = [{"name": a.name, "amount": a.amount} for a in sorted(allowances, key=lambda a: (a.position, a.name))]
    gross = t.basic + sum(int(x["amount"]) for x in allow)
    joining_cut = 0 if employed >= dim else gross - round(gross * min(employed, DAYS_FOR_PAY) / DAYS_FOR_PAY)
    c = (await counts(db, [u.id], first, last))[u.id] if employed else {"A": 0, "L": 0, "V": 0}
    split = await leave_split(db, u.id, p.leave_quota if p else 10, first, last) if employed else {"unpaid": 0}
    cut_days = c["A"] + split["unpaid"] + c["L"] // LATES_PER_DAY
    absence_cut = min(round(gross * cut_days / DAYS_FOR_PAY), gross - joining_cut)
    tax, fund = t.tax, fund_amount(t)
    others = slip.others if slip else []
    left = gross - joining_cut - absence_cut - tax - fund - _others_total(others)
    parts: dict = {}
    for a in sorted(advances, key=lambda a: (a.given_on, str(a.id))):
        if a.given_on > end or left <= 0:
            continue
        due = min(a.instalment, a.amount - done.get(str(a.id), 0), left)
        if due > 0:
            parts[str(a.id)] = due
            left -= due
    if slip is None:
        slip = PaySlip(run_id=run.id, user_id=u.id)
        db.add(slip)
    slip.name, slip.code, slip.designation = u.full_name, u.username, p.designation if p else ""
    slip.basic, slip.allowances, slip.gross = t.basic, allow, gross
    slip.days_in_month, slip.days_employed = dim, employed
    slip.absent, slip.late, slip.leave, slip.unpaid_leave, slip.cut_days = c["A"], c["L"], c["V"], split["unpaid"], cut_days
    slip.joining_cut, slip.absence_cut, slip.tax, slip.fund_name, slip.fund = joining_cut, absence_cut, tax, t.fund_name if fund else "", fund
    slip.advance_cut, slip.advance_parts = sum(parts.values()), parts
    slip.others = others
    slip.net = gross - joining_cut - absence_cut - tax - fund - slip.advance_cut - _others_total(others)
    slip.pay_by, slip.bank_account = t.pay_by, t.bank_account
    return slip


async def build(db: AsyncSession, run: PayRun) -> dict:
    """(Re)work out every slip of a draft run: everyone employed some day of the month who has a salary."""
    start, end = month_range(run.month)
    people = [(u, p) for u, p in await _staff(db)
              if (p is None or ((p.joined_on is None or p.joined_on <= end) and (p.left_on is None or p.left_on >= start)))
              and (u.is_active or (p and p.left_on and p.left_on >= start))]
    terms = {t.user_id: t for t in (await db.execute(select(SalaryTerms))).scalars()}
    allow: dict = {}
    for a in (await db.execute(select(Allowance))).scalars():
        allow.setdefault(a.user_id, []).append(a)
    adv: dict = {}
    for ad in (await db.execute(select(Advance))).scalars():
        adv.setdefault(ad.user_id, []).append(ad)
    done = await recovered(db, before_run=run.id)
    old = {s.user_id: s for s in (await db.execute(select(PaySlip).where(PaySlip.run_id == run.id))).scalars()}
    keep, missing = set(), []
    for u, p in people:
        t = terms.get(u.id)
        if t is None or t.basic <= 0:
            missing.append(u.full_name)
            continue
        await work_out(db, run, u, p, t, allow.get(u.id, []), adv.get(u.id, []), done, old.get(u.id))
        keep.add(u.id)
    for uid, s in old.items():
        if uid not in keep:
            await db.delete(s)
    return {"slips": len(keep), "no_salary": missing}


def recount(slip: PaySlip) -> None:
    """After the typed deductions change: the net again (advance cut kept as worked out)."""
    slip.net = slip.gross - slip.joining_cut - slip.absence_cut - slip.tax - slip.fund - slip.advance_cut - _others_total(slip.others)
