"""Working out a student's fee for a month: the fees of their class on their campus, their transport, and the one biggest
discount off the tuition fee."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.fees.models import FeeAmount, FeeHead, FeeSettings, Kind, StudentFee
from app.school.models import Section, Session
from app.students.models import Status, Student

DEFAULT_HEADS = (("Tuition fee", Kind.MONTHLY, "", True), ("Admission fee", Kind.ONCE, "", False),
                 ("Annual charges", Kind.MONTHS, "4", False), ("Exam charges", Kind.MONTHS, "9,3", False))
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


async def settings_row(db: AsyncSession) -> FeeSettings:
    """The school's fee rules; the first time, the rules start empty and the usual kinds of fee are added."""
    s = await db.get(FeeSettings, 1)
    if s is None:
        s = FeeSettings(id=1, due_day=10, fine_per_day=0, fine_cap=0, sibling_percent=0, staff_child_percent=0)
        db.add(s)
        if (await db.execute(select(FeeHead.id).limit(1))).first() is None:
            for i, (name, kind, months, tuition) in enumerate(DEFAULT_HEADS):
                db.add(FeeHead(name=name, kind=kind, months=months, is_tuition=tuition, is_active=True, position=i))
        await db.flush()
    return s


def month_numbers(text: str) -> list[int]:
    out = []
    for part in (text or "").replace(" ", "").split(","):
        if part.isdigit() and 1 <= int(part) <= 12 and int(part) not in out:
            out.append(int(part))
    return out


@dataclass
class Discount:
    kind: str           # SIBLING, STAFF_CHILD, SCHOLARSHIP, FIXED
    label: str
    amount: int


@dataclass
class MonthFee:
    lines: list[tuple[str, int]] = field(default_factory=list)      # (name, rupees), before the discount
    tuition: int = 0
    discount: Discount | None = None
    could_have: list[Discount] = field(default_factory=list)        # every discount that applies (only the biggest is given)
    problem: str = ""

    @property
    def total(self) -> int:
        return sum(a for _, a in self.lines) - (self.discount.amount if self.discount else 0)


async def sibling_place(db: AsyncSession, s: Student) -> int:
    """0 for the eldest studying child of the family, 1 for the next ... (by date of birth, then admission number)."""
    kids = (await db.execute(select(Student.id).where(Student.family_id == s.family_id, Student.status == Status.ACTIVE)
                             .order_by(Student.date_of_birth, Student.admission_no))).scalars().all()
    return kids.index(s.id) if s.id in kids else 0


def best_discount(tuition: int, rules: FeeSettings, terms: StudentFee | None, place: int) -> tuple[Discount | None, list[Discount]]:
    found: list[Discount] = []
    if place > 0 and rules.sibling_percent and not (terms and terms.no_sibling_discount):
        found.append(Discount("SIBLING", f"Sibling discount {rules.sibling_percent}%", tuition * rules.sibling_percent // 100))
    if terms and terms.staff_child and rules.staff_child_percent:
        found.append(Discount("STAFF_CHILD", f"Staff child discount {rules.staff_child_percent}%", tuition * rules.staff_child_percent // 100))
    if terms and terms.scholarship_percent:
        found.append(Discount("SCHOLARSHIP", f"Scholarship {terms.scholarship_percent}%", tuition * terms.scholarship_percent // 100))
    if terms and terms.fixed_discount:
        found.append(Discount("FIXED", "Discount", min(terms.fixed_discount, tuition)))
    found = [d for d in found if d.amount > 0]
    return (max(found, key=lambda d: d.amount) if found else None), found


async def fee_for_month(db: AsyncSession, s: Student, month: date, *, with_admission: bool = False) -> MonthFee:
    """The fees one student pays for one month (month = any day in it). Fees of kind ONCE only when with_admission."""
    out = MonthFee()
    sec = await db.get(Section, s.section_id) if s.section_id else None
    if sec is None:
        out.problem = "The student is not in a section."
        return out
    sess = await db.get(Session, sec.session_id)
    assert sess is not None
    rules = await settings_row(db)
    heads = (await db.execute(select(FeeHead).where(FeeHead.is_active).order_by(FeeHead.position, FeeHead.name))).scalars().all()
    amounts = {a.head_id: a.amount for a in (await db.execute(select(FeeAmount).where(
        FeeAmount.session_id == sess.id, FeeAmount.class_id == sec.class_id, FeeAmount.campus_id == sec.campus_id))).scalars()}
    for h in heads:
        due = h.kind == Kind.MONTHLY or (h.kind == Kind.MONTHS and month.month in month_numbers(h.months)) or (h.kind == Kind.ONCE and with_admission)
        if due and amounts.get(h.id):
            out.lines.append((h.name, amounts[h.id]))
            if h.is_tuition:
                out.tuition += amounts[h.id]
    terms = await db.get(StudentFee, s.id)
    if terms and terms.transport:
        out.lines.append(("Transport", terms.transport))
    out.discount, out.could_have = best_discount(out.tuition, rules, terms, await sibling_place(db, s))
    return out


def month_name(d: date) -> str:
    return f"{MONTHS[d.month - 1]} {d.year}"


def as_dict(m: MonthFee) -> dict:
    return {"lines": [{"name": n, "amount": a} for n, a in m.lines], "tuition": m.tuition,
            "discount": {"kind": m.discount.kind, "label": m.discount.label, "amount": m.discount.amount} if m.discount else None,
            "could_have": [{"kind": d.kind, "label": d.label, "amount": d.amount} for d in m.could_have],
            "total": m.total, "problem": m.problem}

