"""Staff (Phase 5a). Owner's decisions (December 2026):
- staff sign in with their employee code (EMP-0001 ...); only school admins add staff and change their roles
- support staff (peons, guards, drivers) have a record, attendance and pay, but no sign-in
- the office marks staff attendance each school day: present, absent, late or on leave (Sundays and the school's
  holidays are off)
- each person has a yearly quota of paid leave (10 to start); leave beyond it is unpaid; an absence without leave is
  always unpaid; 3 lates count as 1 absent day (used by payroll)
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.auth.models import Role
from app.core.db import Base, TimeMixin

STAFF_ROLES = (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.ACCOUNTS, Role.TEACHER)
LATES_PER_DAY = 3


class StaffProfile(TimeMixin, Base):
    """What the school keeps about a member of staff (their sign-in is the user)."""
    __tablename__ = "staff_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    designation: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    cnic: Mapped[str] = mapped_column(String(15), nullable=False, default="")
    mobile: Mapped[str] = mapped_column(String(11), nullable=False, default="")
    gender: Mapped[str] = mapped_column(String(1), nullable=False, default="")
    address: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    qualification: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    joined_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    left_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    left_reason: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    campus_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("campuses.id", ondelete="SET NULL"), nullable=True)
    leave_quota: Mapped[int] = mapped_column(Integer, nullable=False, default=10)       # paid leave days a session
    signs_in: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)       # False: support staff (peon, guard, driver)


class StaffDay(Base):
    """One person's mark on one school day (not marked = present)."""
    __tablename__ = "staff_attendance"
    __table_args__ = (CheckConstraint("mark IN ('P', 'A', 'L', 'V')", name="mark"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    on: Mapped[date] = mapped_column(Date, primary_key=True, index=True)
    mark: Mapped[str] = mapped_column(String(1), nullable=False)
    note: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    marked_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class StaffRegister(Base):
    """The staff attendance of a day was taken (so 'not taken yet' differs from 'everyone present')."""
    __tablename__ = "staff_registers"

    on: Mapped[date] = mapped_column(Date, primary_key=True)
    taken_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
