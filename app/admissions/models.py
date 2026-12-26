"""Admissions (Phase 1b). Owner's decisions (December 2026):
- steps: inquiry -> form -> test -> admitted; the full form can be filled bit by bit from the first inquiry
- each applicant gets an application number APP-<session start year>-<serial> and a printable test slip
- each class (in each session) sets whether it holds an entry test and an interview, and out of how many marks
- the entry test needs 33% to pass, in every class that holds one
- Class 11 (stage HSSC1) has a merit list per campus and group with its own seats:
  merit = Matric 50% + entry test 30% + interview 20%; a tie goes to the higher Matric marks, then the older candidate;
  Matric must be passed (33%); the school's own Class 10 students are on the same list as outsiders
- teachers who mark the test are chosen per class, each session; admins, the principal and campus heads may also mark
- those offered a seat are admitted when they come; applicants can be admitted into the current or the next session
"""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimeMixin


class Step:
    INQUIRY = "INQUIRY"        # some details known; the form is not complete
    FORM = "FORM"              # the form is complete; waiting for the test (or for admission when there is no test)
    TESTED = "TESTED"          # the marks are in
    ADMITTED = "ADMITTED"
    CLOSED = "CLOSED"          # not admitted (withdrew, failed, did not come ...), with the reason
    ALL = (INQUIRY, FORM, TESTED, ADMITTED, CLOSED)
    LABELS = {INQUIRY: "Inquiry", FORM: "Form complete", TESTED: "Tested", ADMITTED: "Admitted", CLOSED: "Closed"}

PASS_PERCENT = 33
MERIT_WEIGHTS = (50, 30, 20)          # Matric, entry test, interview


class AdmissionClass(IdMixin, TimeMixin, Base):
    """How one class admits in one session: its test and interview, when and where the test is."""
    __tablename__ = "admission_classes"
    __table_args__ = (UniqueConstraint("session_id", "class_id", name="uq_admission_classes_place"),
                      CheckConstraint("test_total IS NULL OR test_total > 0", name="test_total"),
                      CheckConstraint("interview_total IS NULL OR interview_total > 0", name="interview_total"))

    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False)
    class_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), nullable=False)
    test_total: Mapped[int | None] = mapped_column(Integer, nullable=True)            # None = no entry test
    interview_total: Mapped[int | None] = mapped_column(Integer, nullable=True)       # None = no interview
    test_when: Mapped[str] = mapped_column(String(80), nullable=False, default="")   # printed on the slip, e.g. "Sat 4 Apr 2026, 9:00 AM"
    test_place: Mapped[str] = mapped_column(String(120), nullable=False, default="")


class Examiner(Base):
    """A teacher who marks one class's admission test (and interview) in one session."""
    __tablename__ = "admission_examiners"

    admission_class_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("admission_classes.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)


class Seats(IdMixin, Base):
    """Class 11 seats for one group at one campus in one session."""
    __tablename__ = "admission_seats"
    __table_args__ = (UniqueConstraint("session_id", "campus_id", "group_id", name="uq_admission_seats_place"),
                      CheckConstraint("seats >= 0", name="seats"))

    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False)
    campus_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campuses.id", ondelete="CASCADE"), nullable=False)
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("class_groups.id", ondelete="CASCADE"), nullable=False)
    seats: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class AppCounter(Base):
    __tablename__ = "application_counters"

    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Applicant(IdMixin, TimeMixin, Base):
    """One child applying for one class in one session. Holds the whole admission form, filled bit by bit."""
    __tablename__ = "applicants"
    __table_args__ = (CheckConstraint("step IN ('INQUIRY', 'FORM', 'TESTED', 'ADMITTED', 'CLOSED')", name="step"),
                      CheckConstraint("gender IN ('', 'M', 'F')", name="gender"))

    application_no: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)     # APP-2026-0001
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sessions.id", ondelete="RESTRICT"), nullable=False, index=True)
    class_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("classes.id", ondelete="RESTRICT"), nullable=False, index=True)
    group_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("class_groups.id", ondelete="RESTRICT"), nullable=True)
    campus_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campuses.id", ondelete="RESTRICT"), nullable=False, index=True)
    step: Mapped[str] = mapped_column(String(10), nullable=False, default=Step.INQUIRY, index=True)
    closed_reason: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    how_heard: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    notes: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    existing_student_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("students.id", ondelete="SET NULL"), nullable=True)   # own Class 10 students

    # the student (as on the admission form; empty until known)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    gender: Mapped[str] = mapped_column(String(1), nullable=False, default="")
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    b_form: Mapped[str] = mapped_column(String(15), nullable=False, default="")
    religion: Mapped[str] = mapped_column(String(30), nullable=False, default="Islam")
    nationality: Mapped[str] = mapped_column(String(40), nullable=False, default="Pakistani")
    blood_group: Mapped[str] = mapped_column(String(3), nullable=False, default="")
    medical_notes: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    previous_school: Mapped[str] = mapped_column(String(150), nullable=False, default="")
    previous_class: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    previous_result: Mapped[str] = mapped_column(String(150), nullable=False, default="")
    photo: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    # the family
    guardian_cnic: Mapped[str] = mapped_column(String(15), nullable=False, default="")
    father_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    guardian_relation: Mapped[str] = mapped_column(String(20), nullable=False, default="Father")
    guardian_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    mother_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    mother_cnic: Mapped[str] = mapped_column(String(15), nullable=False, default="")
    mobile: Mapped[str] = mapped_column(String(11), nullable=False)
    mobile2: Mapped[str] = mapped_column(String(11), nullable=False, default="")
    address: Mapped[str] = mapped_column(String(250), nullable=False, default="")
    # marks
    matric_obtained: Mapped[int | None] = mapped_column(Integer, nullable=True)
    matric_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    test_marks: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    interview_marks: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    # the result
    student_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("students.id", ondelete="SET NULL"), nullable=True)
    admitted_section_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sections.id", ondelete="SET NULL"), nullable=True)
