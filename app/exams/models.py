"""Exams and report cards (Phase 4). Owner's decisions (December 2026):
- a school admin creates any exams in a session (First term, Mid term, Final ...), each for the classes that sit it
- each paper's marks are entered by the section's subject teacher (or its class teacher, or the office)
- report cards: each subject's marks and grade, the total and %, the grade, and the position in the section
- grades: A+ 80%, A 70%, B 60%, C 50%, D 40%, E 33%, F below (the school can change the scale)
Assumptions written down (to check with the owner): a student passes when every subject reaches its pass marks; positions
are given to students who passed, by % (equal % share a position: 1, 1, 3).
"""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimeMixin

DEFAULT_SCALE = [{"min": 80, "grade": "A+", "remark": "Outstanding"}, {"min": 70, "grade": "A", "remark": "Excellent"},
                 {"min": 60, "grade": "B", "remark": "Very good"}, {"min": 50, "grade": "C", "remark": "Good"},
                 {"min": 40, "grade": "D", "remark": "Fair"}, {"min": 33, "grade": "E", "remark": "Pass"}, {"min": 0, "grade": "F", "remark": "Fail"}]


class ExamState:
    DRAFT = "DRAFT"            # being set up: papers and their marks
    MARKING = "MARKING"        # teachers enter marks
    PUBLISHED = "PUBLISHED"    # report cards: parents and students see them
    ALL = (DRAFT, MARKING, PUBLISHED)
    LABELS = {DRAFT: "Being set up", MARKING: "Marks being entered", PUBLISHED: "Results out"}


class Teaching(Base):
    """Who teaches a subject in a section (enters its marks; the timetable uses it too)."""
    __tablename__ = "teaching"

    section_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sections.id", ondelete="CASCADE"), primary_key=True)
    subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), primary_key=True)
    teacher_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)


class ExamSettings(Base):
    __tablename__ = "exam_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    scale: Mapped[list] = mapped_column(JSONB, nullable=False, default=lambda: list(DEFAULT_SCALE))


class Exam(IdMixin, TimeMixin, Base):
    __tablename__ = "exams"
    __table_args__ = (UniqueConstraint("session_id", "name", name="uq_exams_session_name"),
                      CheckConstraint("state IN ('DRAFT', 'MARKING', 'PUBLISHED')", name="state"))

    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    starts_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    state: Mapped[str] = mapped_column(String(10), nullable=False, default=ExamState.DRAFT)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Paper(IdMixin, Base):
    """One subject of one class in an exam, with its marks (the subject's own, or less for a short test)."""
    __tablename__ = "exam_papers"
    __table_args__ = (UniqueConstraint("exam_id", "subject_id", name="uq_exam_papers_exam_subject"),
                      CheckConstraint("total_marks > 0 AND pass_marks >= 0 AND pass_marks <= total_marks", name="marks"))

    exam_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    total_marks: Mapped[int] = mapped_column(Integer, nullable=False)
    pass_marks: Mapped[int] = mapped_column(Integer, nullable=False)
    on: Mapped[date | None] = mapped_column(Date, nullable=True)
    counted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)     # off = not in the total (e.g. a subject not examined)


class ExamMark(Base):
    __tablename__ = "exam_marks"
    __table_args__ = (CheckConstraint("marks IS NULL OR marks >= 0", name="marks"),)

    paper_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("exam_papers.id", ondelete="CASCADE"), primary_key=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), primary_key=True)
    marks: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    absent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    entered_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class Remark(Base):
    """The class teacher's remark on a student's report card."""
    __tablename__ = "exam_remarks"

    exam_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"), primary_key=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), primary_key=True)
    text: Mapped[str] = mapped_column(String(300), nullable=False, default="")
