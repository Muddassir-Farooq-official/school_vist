"""Attendance (Phase 3). Owner's decisions (December 2026):
- the class teacher of each section takes the roll call, once a day; the office can take or correct it
- each student, each school day: present, absent, late or on leave
- Sundays are off, and the holidays a school admin adds; no roll call is asked on those days
- parents see their child's attendance and are told in the portal (and by push) when the child is absent
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimeMixin


class Mark:
    PRESENT = "P"
    ABSENT = "A"
    LATE = "L"
    LEAVE = "V"            # on leave (asked for by the parent)
    ALL = (PRESENT, ABSENT, LATE, LEAVE)
    LABELS = {PRESENT: "Present", ABSENT: "Absent", LATE: "Late", LEAVE: "Leave"}
    AT_SCHOOL = (PRESENT, LATE)


class Holiday(IdMixin, TimeMixin, Base):
    """A day, or days, the school is closed (Sundays are always off)."""
    __tablename__ = "holidays"
    __table_args__ = (CheckConstraint("ends_on >= starts_on", name="dates"),)

    name: Mapped[str] = mapped_column(String(80), nullable=False)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    ends_on: Mapped[date] = mapped_column(Date, nullable=False)


class RollCall(Base):
    """A section's roll call on a day was taken (so 'not taken yet' is not the same as 'everyone absent')."""
    __tablename__ = "roll_calls"

    section_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sections.id", ondelete="CASCADE"), primary_key=True)
    on: Mapped[date] = mapped_column(Date, primary_key=True)
    taken_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Attendance(Base):
    """One student's mark on one school day."""
    __tablename__ = "attendance"
    __table_args__ = (CheckConstraint("mark IN ('P', 'A', 'L', 'V')", name="mark"),
                      Index("ix_attendance_section_on", "section_id", "on"))

    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), primary_key=True)
    on: Mapped[date] = mapped_column(Date, primary_key=True)
    section_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sections.id", ondelete="CASCADE"), nullable=False)
    mark: Mapped[str] = mapped_column(String(1), nullable=False)
    note: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    marked_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class MonthLock(Base):
    """A month's attendance is final (as vist_lms locks a course at the end of term): nobody changes a roll call of
    that month; a teacher asks for a correction and a school admin or the principal applies it."""
    __tablename__ = "attendance_locks"

    month: Mapped[str] = mapped_column(String(7), primary_key=True)                     # 2026-11
    locked_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    locked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Fix:
    PENDING, APPROVED, REJECTED = "PENDING", "APPROVED", "REJECTED"
    LABELS = {PENDING: "Waiting", APPROVED: "Approved", REJECTED: "Turned down"}


class Correction(Base):
    """A class teacher asks to change a roll call they can no longer change themselves (too far back, or the month is
    locked); the office approves (the marks change) or turns it down (with a note)."""
    __tablename__ = "attendance_corrections"
    __table_args__ = (CheckConstraint("state IN ('PENDING', 'APPROVED', 'REJECTED')", name="state"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    section_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sections.id", ondelete="CASCADE"), nullable=False, index=True)
    on: Mapped[date] = mapped_column(Date, nullable=False)
    changes: Mapped[list] = mapped_column(JSONB, nullable=False)                         # [{student_id, name, was, mark}]
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    state: Mapped[str] = mapped_column(String(10), nullable=False, default=Fix.PENDING, index=True)
    asked_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str] = mapped_column(String(300), nullable=False, default="")
