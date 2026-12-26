"""Fees, part 1: the setup (Phase 2a). Owner's decisions (December 2026):
- each fee is set per session, per class and per campus (the same class can cost more on one campus)
- kinds of fee: monthly (tuition ...), once at admission (admission fee, on its own challan at admission),
  in chosen months of the year (annual charges, exam charges); transport is set per student
- discounts take money off the tuition fee only: sibling (2nd child onward, eldest pays full, % set by the school),
  staff child (% set by the school), scholarship / merit (% per student), a fixed amount by hand (per student);
  when more than one applies, only the biggest one is given
- a late fine of so many rupees for each day after the due date; Accounts and school admins may reduce or waive it with a reason
- unpaid fees carry to the next challan as arrears; part payments are allowed; a challan prints in 3 copies (bank, school, parent)
- a challan every month, June and July too
Amounts are whole rupees.
"""
from __future__ import annotations

import uuid

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimeMixin


class Kind:
    MONTHLY = "MONTHLY"        # every month of the session
    ONCE = "ONCE"              # once, at admission
    MONTHS = "MONTHS"          # in the months the school chooses (annual charges in April, exam charges in September and March ...)
    ALL = (MONTHLY, ONCE, MONTHS)
    LABELS = {MONTHLY: "Every month", ONCE: "Once, at admission", MONTHS: "In chosen months"}


class FeeSettings(TimeMixin, Base):
    """One row: the school's fee rules."""
    __tablename__ = "fee_settings"
    __table_args__ = (CheckConstraint("due_day BETWEEN 1 AND 28", name="due_day"),
                      CheckConstraint("fine_per_day >= 0 AND fine_cap >= 0", name="fine"),
                      CheckConstraint("sibling_percent BETWEEN 0 AND 100 AND staff_child_percent BETWEEN 0 AND 100", name="percents"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    due_day: Mapped[int] = mapped_column(Integer, nullable=False, default=10)              # fees are due by this day of the month
    fine_per_day: Mapped[int] = mapped_column(Integer, nullable=False, default=0)          # rupees for each day after the due date
    fine_cap: Mapped[int] = mapped_column(Integer, nullable=False, default=0)              # the most fine on one challan; 0 = no limit
    sibling_percent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)       # off the tuition of the 2nd child onward
    staff_child_percent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    bank_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    bank_branch: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    account_title: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    account_no: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    challan_note: Mapped[str] = mapped_column(String(300), nullable=False, default="")    # printed at the foot of every challan


class FeeHead(IdMixin, TimeMixin, Base):
    """A kind of fee the school charges: Tuition fee, Admission fee, Annual charges ..."""
    __tablename__ = "fee_heads"
    __table_args__ = (CheckConstraint("kind IN ('MONTHLY', 'ONCE', 'MONTHS')", name="kind"),)

    name: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(String(8), nullable=False, default=Kind.MONTHLY)
    months: Mapped[str] = mapped_column(String(40), nullable=False, default="")           # MONTHS: "4" or "9,3" (month numbers)
    is_tuition: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)      # discounts come off this one (only one head)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class FeeAmount(IdMixin, Base):
    """How much one fee is, for one class on one campus, in one session."""
    __tablename__ = "fee_amounts"
    __table_args__ = (UniqueConstraint("session_id", "class_id", "campus_id", "head_id", name="uq_fee_amounts_place"),
                      CheckConstraint("amount >= 0", name="amount"))

    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False)
    class_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), nullable=False)
    campus_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campuses.id", ondelete="CASCADE"), nullable=False)
    head_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("fee_heads.id", ondelete="CASCADE"), nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class StudentFee(TimeMixin, Base):
    """One student's own fee terms: transport and discounts. No row = no transport and only the sibling discount."""
    __tablename__ = "student_fees"
    __table_args__ = (CheckConstraint("transport >= 0 AND fixed_discount >= 0", name="amounts"),
                      CheckConstraint("scholarship_percent BETWEEN 0 AND 100", name="scholarship"))

    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), primary_key=True)
    transport: Mapped[int] = mapped_column(Integer, nullable=False, default=0)             # rupees a month; 0 = does not use it
    staff_child: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    scholarship_percent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fixed_discount: Mapped[int] = mapped_column(Integer, nullable=False, default=0)        # rupees a month off the tuition
    no_sibling_discount: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)   # the office turned it off for this child
    note: Mapped[str] = mapped_column(String(200), nullable=False, default="")              # why (e.g. "Scholarship: 1st in Class 8")
