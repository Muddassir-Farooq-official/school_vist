"""Fees, part 1: the setup (Phase 2a). Owner's decisions (December 2026):
- each fee is set per session and per class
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
from datetime import date

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Integer, String, UniqueConstraint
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
    refundable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")   # a security deposit: given back on leaving
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class FeeAmount(IdMixin, Base):
    """How much one fee is, for one class, in one session."""
    __tablename__ = "fee_amounts"
    __table_args__ = (UniqueConstraint("session_id", "class_id", "head_id", name="uq_fee_amounts_place"),
                      CheckConstraint("amount >= 0", name="amount"))

    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False)
    class_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), nullable=False)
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


# ------------------------------------------------------------------ challans (Phase 2b)
class ChallanStatus:
    OPEN = "OPEN"              # nothing paid yet
    PART = "PART"              # some paid
    PAID = "PAID"
    CARRIED = "CARRIED"        # not fully paid when the next challan was made: what was left is on that one as arrears
    CANCELLED = "CANCELLED"
    ALL = (OPEN, PART, PAID, CARRIED, CANCELLED)
    LABELS = {OPEN: "Not paid", PART: "Part paid", PAID: "Paid", CARRIED: "Moved to next challan", CANCELLED: "Cancelled"}


class ChallanKind:
    MONTHLY = "MONTHLY"
    ADMISSION = "ADMISSION"    # the admission fee with the first month's fees, made at admission
    ALL = (MONTHLY, ADMISSION)


class ChallanCounter(Base):
    __tablename__ = "challan_counters"

    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Challan(IdMixin, TimeMixin, Base):
    """One fee challan of one student. What it asks for = fees (after the discount) + arrears; the late fine is worked out when paid."""
    __tablename__ = "fee_challans"
    __table_args__ = (UniqueConstraint("year", "serial", name="uq_fee_challans_serial"),
                      CheckConstraint("status IN ('OPEN', 'PART', 'PAID', 'CARRIED', 'CANCELLED')", name="status"),
                      CheckConstraint("kind IN ('MONTHLY', 'ADMISSION')", name="kind"),
                      CheckConstraint("fees >= 0 AND arrears >= 0 AND paid >= 0 AND fine_paid >= 0", name="amounts"))

    number: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)         # FC-2026-000001
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    serial: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False, default=ChallanKind.MONTHLY)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"), nullable=False, index=True)
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sessions.id", ondelete="RESTRICT"), nullable=False)
    section_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sections.id", ondelete="SET NULL"), nullable=True, index=True)
    class_label: Mapped[str] = mapped_column(String(80), nullable=False, default="")       # as printed: "Class 3 - A"
    month: Mapped[date] = mapped_column(Date, nullable=False, index=True)                  # the 1st of the month it is for
    issued_on: Mapped[date] = mapped_column(Date, nullable=False)
    due_on: Mapped[date] = mapped_column(Date, nullable=False)
    fees: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    arrears: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fine_per_day: Mapped[int] = mapped_column(Integer, nullable=False, default=0)          # the rule when it was made (printed on it)
    fine_cap: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    paid: Mapped[int] = mapped_column(Integer, nullable=False, default=0)                  # towards fees and arrears
    fine_paid: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default=ChallanStatus.OPEN)
    carried_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("fee_challans.id", ondelete="SET NULL"), nullable=True)
    cancel_reason: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    prints: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    @property
    def total(self) -> int:
        return self.fees + self.arrears

    @property
    def balance(self) -> int:
        return max(self.total - self.paid, 0)


class ChallanLine(IdMixin, Base):
    """A line printed on a challan: a fee, the discount (a negative amount), or the arrears."""
    __tablename__ = "fee_challan_lines"

    challan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("fee_challans.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


# ------------------------------------------------------------------ payments (Phase 2c)
class Method:
    CASH = "CASH"              # at the school's counter
    BANK = "BANK"              # paid at the bank: the school enters it when the bank's stamped copy comes back
    ALL = (CASH, BANK)
    LABELS = {CASH: "Cash at school", BANK: "Paid at the bank"}


class ReceiptCounter(Base):
    __tablename__ = "receipt_counters"

    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Payment(IdMixin, TimeMixin, Base):
    """Money received against one challan: towards its fees and arrears, and towards the late fine (worked out on the day paid)."""
    __tablename__ = "fee_payments"
    __table_args__ = (UniqueConstraint("year", "serial", name="uq_fee_payments_serial"),
                      CheckConstraint("method IN ('CASH', 'BANK')", name="method"),
                      CheckConstraint("amount >= 0 AND fine >= 0 AND fine_due >= 0 AND amount + fine > 0", name="amounts"))

    receipt_no: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)      # RC-2026-000001
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    serial: Mapped[int] = mapped_column(Integer, nullable=False)
    challan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("fee_challans.id", ondelete="RESTRICT"), nullable=False, index=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"), nullable=False, index=True)
    paid_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)                           # towards fees and arrears
    fine: Mapped[int] = mapped_column(Integer, nullable=False, default=0)                  # towards the late fine
    fine_due: Mapped[int] = mapped_column(Integer, nullable=False, default=0)              # the fine that was due that day
    waive_reason: Mapped[str] = mapped_column(String(200), nullable=False, default="")     # when less fine was taken than was due
    method: Mapped[str] = mapped_column(String(4), nullable=False, default=Method.CASH)
    reference: Mapped[str] = mapped_column(String(60), nullable=False, default="")         # the bank's scroll / transaction no.
    received_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    cancelled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cancel_reason: Mapped[str] = mapped_column(String(200), nullable=False, default="")


# ------------------------------------------------------------------ fines and other charges (11.9)
class ChargeKind:
    FINE = "FINE"              # late coming, discipline, a lost ID card, damage …
    CHARGE = "CHARGE"          # extra classes, a trip, the board's exam fee, books, uniform, lunch or van by the day
    DUES = "DUES"              # dues from before the portal (11.10: Previous dues), brought in once
    ALL = (FINE, CHARGE, DUES)
    LABELS = {FINE: "Fine", CHARGE: "Charge", DUES: "Previous dues"}


class ChargeItem(IdMixin, Base):
    """The school's list of fines and charges, with a usual amount (0 = typed each time) and whether it is by the day."""
    __tablename__ = "fee_charge_items"

    name: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(String(8), nullable=False, default=ChargeKind.FINE)
    amount: Mapped[int] = mapped_column(Integer, nullable=False, default=0)                # a day's amount when per_day
    per_day: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class ChargeStatus:
    WAITING = "WAITING"        # goes on the student's next challan
    ON_CHALLAN = "ON_CHALLAN"
    ASKED = "ASKED"            # someone asked to let it off: waits for a school admin (Approvals)
    LET_OFF = "LET_OFF"
    CANCELLED = "CANCELLED"    # given by mistake
    LABELS = {WAITING: "Waiting for the next challan", ON_CHALLAN: "On a challan", ASKED: "Let-off asked", LET_OFF: "Let off", CANCELLED: "Cancelled"}


class StudentCharge(IdMixin, TimeMixin, Base):
    """A fine or charge given to one student; it goes on their next challan (or on the open one, when asked)."""
    __tablename__ = "fee_student_charges"
    __table_args__ = (CheckConstraint("amount > 0", name="amount"),)

    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    note: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    days: Mapped[int | None] = mapped_column(Integer, nullable=True)                      # by-the-day items: how many days
    month: Mapped[date] = mapped_column(Date, nullable=False)                             # the first challan it may go on (1st of the month)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default=ChargeStatus.WAITING, index=True)
    challan_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("fee_challans.id", ondelete="SET NULL"), nullable=True)
    batch: Mapped[str] = mapped_column(String(80), nullable=False, default="")            # given to many at once: what for ("Trip to Murree")
    given_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    let_off_reason: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    asked_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decision_note: Mapped[str] = mapped_column(String(200), nullable=False, default="")
# ------------------------------------------------------------------ refunds and credit (11.10)
class RefundKind:
    OVERPAID = "OVERPAID"      # paid twice, or more than was owed
    ADMISSION = "ADMISSION"    # the admission was cancelled: part of the admission fee back
    DEPOSIT = "DEPOSIT"        # the security deposit, given back when the student leaves
    ALL = (OVERPAID, ADMISSION, DEPOSIT)
    LABELS = {OVERPAID: "Paid twice / overpaid", ADMISSION: "Admission cancelled", DEPOSIT: "Security deposit on leaving"}


class RefundStatus:
    ASKED = "ASKED"            # waits for a school admin (Approvals)
    PAID = "PAID"              # money given back
    CREDITED = "CREDITED"      # kept as credit: comes off the next challan
    TURNED_DOWN = "TURNED_DOWN"
    LABELS = {ASKED: "Waiting for approval", PAID: "Paid back", CREDITED: "Credit on the next challan", TURNED_DOWN: "Turned down"}


class Refund(IdMixin, TimeMixin, Base):
    """Money owed back to a family: paid back (cash or bank) or kept as credit for the next challan. A school admin approves it."""
    __tablename__ = "fee_refunds"
    __table_args__ = (CheckConstraint("amount > 0", name="amount"), CheckConstraint("how IN ('CASH', 'BANK', 'CREDIT')", name="how"))

    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    how: Mapped[str] = mapped_column(String(6), nullable=False)                           # CASH / BANK back, or CREDIT on the next challan
    reference: Mapped[str] = mapped_column(String(60), nullable=False, default="")        # the receipt or bank scroll it is about
    reason: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default=RefundStatus.ASKED, index=True)
    asked_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decision_note: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    paid_on: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)          # cash or bank: the day it was given back


class Credit(IdMixin, TimeMixin, Base):
    """A student's credit: + from a refund kept as credit, − when it comes off a challan."""
    __tablename__ = "fee_credits"

    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    refund_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("fee_refunds.id", ondelete="SET NULL"), nullable=True)
    challan_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("fee_challans.id", ondelete="SET NULL"), nullable=True)
    note: Mapped[str] = mapped_column(String(200), nullable=False, default="")
