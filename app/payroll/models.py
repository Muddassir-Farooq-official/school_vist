"""Payroll (Phase 5b). Owner's decisions (December 2026):
- each person: a monthly basic salary plus allowances (house rent, conveyance ...): together the gross
- an unpaid day cuts gross / 30; unpaid days = absences + leave beyond the yearly quota + one day for every 3 lates
- deductions: advances (given once, recovered in monthly instalments), income tax (an amount per person), EOBI or
  provident fund (an amount, or a % of the basic), and any other typed on the month's slip
- pay slips are printed; staff see their own once the month is final
Assumption to confirm: someone who joins or leaves mid-month is paid gross / 30 for each day employed.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimeMixin


class PayBy:
    CASH, BANK, CHEQUE = "CASH", "BANK", "CHEQUE"
    ALL = (CASH, BANK, CHEQUE)
    LABELS = {CASH: "Cash", BANK: "Bank transfer", CHEQUE: "Cheque"}


class SalaryTerms(TimeMixin, Base):
    """What a person is paid each month (before the month's cuts)."""
    __tablename__ = "salary_terms"
    __table_args__ = (CheckConstraint("basic >= 0 AND tax >= 0 AND fund_value >= 0", name="amounts"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    basic: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tax: Mapped[int] = mapped_column(Integer, nullable=False, default=0)                       # income tax a month
    fund_name: Mapped[str] = mapped_column(String(40), nullable=False, default="EOBI")          # EOBI, Provident fund ...
    fund_percent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)          # True: % of the basic
    fund_value: Mapped[float] = mapped_column(Numeric(10, 2), nullable=False, default=0)
    pay_by: Mapped[str] = mapped_column(String(10), nullable=False, default=PayBy.CASH)
    bank_account: Mapped[str] = mapped_column(String(60), nullable=False, default="")


class Allowance(IdMixin, Base):
    """A standing monthly allowance of one person."""
    __tablename__ = "salary_allowances"
    __table_args__ = (CheckConstraint("amount > 0", name="amount"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Advance(IdMixin, TimeMixin, Base):
    """Money given ahead of salary, recovered from final pay slips in monthly instalments."""
    __tablename__ = "salary_advances"
    __table_args__ = (CheckConstraint("amount > 0 AND instalment > 0", name="amounts"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    instalment: Mapped[int] = mapped_column(Integer, nullable=False)
    given_on: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    given_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class RunState:
    DRAFT, FINAL = "DRAFT", "FINAL"


class PayRun(IdMixin, TimeMixin, Base):
    """A month's pay sheet. A draft is worked out again whenever asked; a final one is locked and counts the advances
    it recovers."""
    __tablename__ = "pay_runs"

    month: Mapped[str] = mapped_column(String(7), nullable=False, unique=True)                   # 2026-12
    state: Mapped[str] = mapped_column(String(10), nullable=False, default=RunState.DRAFT)
    made_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    final_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    final_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PaySlip(IdMixin, Base):
    """One person's month: a copy of everything it was worked out from, so a final slip never changes."""
    __tablename__ = "pay_slips"
    __table_args__ = (UniqueConstraint("run_id", "user_id", name="run_user"),)

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pay_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    designation: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    basic: Mapped[int] = mapped_column(Integer, nullable=False)
    allowances: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)                # [{name, amount}]
    gross: Mapped[int] = mapped_column(Integer, nullable=False)
    days_in_month: Mapped[int] = mapped_column(Integer, nullable=False)
    days_employed: Mapped[int] = mapped_column(Integer, nullable=False)
    absent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    late: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    leave: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unpaid_leave: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cut_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    joining_cut: Mapped[int] = mapped_column(Integer, nullable=False, default=0)                # not employed the whole month
    absence_cut: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tax: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fund_name: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    fund: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    advance_cut: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    advance_parts: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)            # {advance id: amount}
    others: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)                   # [{name, amount}] typed this month
    net: Mapped[int] = mapped_column(Integer, nullable=False)
    pay_by: Mapped[str] = mapped_column(String(10), nullable=False, default=PayBy.CASH)
    bank_account: Mapped[str] = mapped_column(String(60), nullable=False, default="")
    note: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    paid_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    paid_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    made_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
