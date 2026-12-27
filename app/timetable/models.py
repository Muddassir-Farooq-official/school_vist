"""Timetable and diary (Phase 4b).
- the school's periods (the same times each day; breaks too), set by a school admin
- each section's week, Monday to Saturday (Sunday is off): a subject and its teacher in each period; a teacher cannot be
  in two sections in the same period
- the diary: each day, the homework and notes of each subject, written by its teacher (or the class teacher); parents see it
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, time

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text, Time, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")


class Period(IdMixin, Base):
    __tablename__ = "periods"
    __table_args__ = (CheckConstraint("ends > starts", name="times"),)

    name: Mapped[str] = mapped_column(String(30), nullable=False)          # "1", "2" ... or "Break"
    starts: Mapped[time] = mapped_column(Time, nullable=False)
    ends: Mapped[time] = mapped_column(Time, nullable=False)
    is_break: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Slot(Base):
    """A section's period on one weekday (0 = Monday ... 5 = Saturday)."""
    __tablename__ = "timetable_slots"
    __table_args__ = (CheckConstraint("weekday BETWEEN 0 AND 5", name="weekday"),)

    section_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sections.id", ondelete="CASCADE"), primary_key=True)
    weekday: Mapped[int] = mapped_column(Integer, primary_key=True)
    period_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("periods.id", ondelete="CASCADE"), primary_key=True)
    subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    teacher_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)


class DiaryEntry(IdMixin, Base):
    __tablename__ = "diary_entries"
    __table_args__ = (UniqueConstraint("section_id", "on", "subject_id", name="uq_diary_entries_section_day_subject", postgresql_nulls_not_distinct=True),)

    section_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sections.id", ondelete="CASCADE"), nullable=False, index=True)
    on: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    subject_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), nullable=True)   # empty = a note for the day
    text: Mapped[str] = mapped_column(Text, nullable=False)
    written_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    written_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


# ------------------------------------------------------------------ the timetable wizard and its automatic maker (11.5)
class TimetableSettings(Base):
    """The school's rules for making the timetable (one row)."""
    __tablename__ = "timetable_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    days: Mapped[str] = mapped_column(String(20), nullable=False, default="0,1,2,3,4,5")     # school days: 0 = Monday ... 5 = Saturday
    teacher_max_per_day: Mapped[int] = mapped_column(Integer, nullable=False, default=6)     # the most lessons one teacher has in a day; 0 = no limit
    same_subject_per_day: Mapped[int] = mapped_column(Integer, nullable=False, default=1)    # the most periods of one subject in a section's day (a double counts 2)


class SubjectLoad(Base):
    """How many periods a week a subject has, and whether two may be together (a double period, e.g. a practical)."""
    __tablename__ = "timetable_subject_loads"

    subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), primary_key=True)
    per_week: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    doubles: Mapped[int] = mapped_column(Integer, nullable=False, default=0)                 # how many of them come as a double period

    __table_args__ = (CheckConstraint("per_week >= 0 AND per_week <= 20 AND doubles >= 0 AND doubles * 2 <= per_week", name="subject_load"),)


class TeacherBusy(Base):
    """A period a teacher cannot teach (another job, a part-timer's day off): the maker leaves it free."""
    __tablename__ = "timetable_teacher_busy"

    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    weekday: Mapped[int] = mapped_column(Integer, primary_key=True)
    period_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("periods.id", ondelete="CASCADE"), primary_key=True)


class TimetableDraft(IdMixin, Base):
    """A timetable the maker worked out, kept until a school admin publishes it (it then replaces those sections' weeks) or throws it away."""
    __tablename__ = "timetable_drafts"

    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False)
    sections: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)              # the section ids it is for
    slots: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)                 # [{section_id, weekday, period_id, subject_id, teacher_id}]
    unplaced: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)              # [{section_id, subject_id, teacher_id, missing, why}]
    made_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    made_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
