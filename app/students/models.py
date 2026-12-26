"""Students and their families (Phase 1a). Owner's decisions (December 2026):
- admission numbers are <session start year>-<serial>, e.g. 2026-001; one serial for the whole school (all campuses)
- brothers and sisters are one family, found by the father's / guardian's CNIC
- the parent's sign-in (username = their mobile number) is made when their first child is admitted
- a student may sign in (username = admission number) only if the school switched that on in setup
- B-Form, father's/guardian's CNIC, photo and the previous school are required; the previous school is not asked for
  children joining the school's first class (e.g. Playgroup)
- roll numbers are given in admission order inside each section; staff can renumber a section
"""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, TimeMixin


class Status:
    ACTIVE = "ACTIVE"
    LEFT = "LEFT"                 # Phase 1d: left the school (certificate)
    STRUCK_OFF = "STRUCK_OFF"     # Phase 1d: struck off (long absence / no fee); can be re-admitted
    ALL = (ACTIVE, LEFT, STRUCK_OFF)
    LABELS = {ACTIVE: "Studying", LEFT: "Left", STRUCK_OFF: "Struck off"}


GENDERS = {"M": "Male", "F": "Female"}
BLOOD_GROUPS = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")
RELATIONS = ("Father", "Mother", "Grandfather", "Grandmother", "Uncle", "Aunt", "Brother", "Sister", "Guardian")


class Family(IdMixin, TimeMixin, Base):
    """The children of one father / guardian, found by the guardian's CNIC. One parent sign-in, later one fee voucher."""
    __tablename__ = "families"

    guardian_cnic: Mapped[str] = mapped_column(String(15), nullable=False, unique=True)     # 12345-1234567-1
    father_name: Mapped[str] = mapped_column(String(120), nullable=False)
    guardian_relation: Mapped[str] = mapped_column(String(20), nullable=False, default="Father")
    guardian_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")     # when the guardian is not the father
    mother_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    mother_cnic: Mapped[str] = mapped_column(String(15), nullable=False, default="")
    mobile: Mapped[str] = mapped_column(String(11), nullable=False)                        # 03001234567
    mobile2: Mapped[str] = mapped_column(String(11), nullable=False, default="")
    address: Mapped[str] = mapped_column(String(250), nullable=False, default="")
    parent_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    students: Mapped[list["Student"]] = relationship(back_populates="family", lazy="raise", order_by="Student.date_of_birth")


class Student(IdMixin, TimeMixin, Base):
    __tablename__ = "students"
    __table_args__ = (CheckConstraint("gender IN ('M', 'F')", name="gender"),
                      CheckConstraint("status IN ('ACTIVE', 'LEFT', 'STRUCK_OFF')", name="status"),
                      UniqueConstraint("admission_year", "admission_serial", name="uq_students_admission_serial"),
                      Index("uq_students_roll", "section_id", "roll_no", unique=True, postgresql_where=text("status = 'ACTIVE'")),
                      Index("ix_students_name", "full_name"))

    admission_no: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)     # 2026-001, or the school's old number (uploaded)
    admission_year: Mapped[int | None] = mapped_column(Integer, nullable=True)            # None for an uploaded student with an old number
    admission_serial: Mapped[int | None] = mapped_column(Integer, nullable=True)
    admitted_on: Mapped[date] = mapped_column(Date, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    gender: Mapped[str] = mapped_column(String(1), nullable=False)
    date_of_birth: Mapped[date] = mapped_column(Date, nullable=False)
    b_form: Mapped[str] = mapped_column(String(15), nullable=False, unique=True)
    religion: Mapped[str] = mapped_column(String(30), nullable=False, default="Islam")
    nationality: Mapped[str] = mapped_column(String(40), nullable=False, default="Pakistani")
    blood_group: Mapped[str] = mapped_column(String(3), nullable=False, default="")
    medical_notes: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    previous_school: Mapped[str] = mapped_column(String(150), nullable=False, default="")
    previous_class: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    previous_result: Mapped[str] = mapped_column(String(150), nullable=False, default="")   # e.g. board roll no. and marks
    photo: Mapped[str] = mapped_column(String(80), nullable=False, default="")               # file name in <storage>/photos/
    status: Mapped[str] = mapped_column(String(12), nullable=False, default=Status.ACTIVE)
    uploaded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")   # came from the spreadsheet upload
    admitted_class: Mapped[str] = mapped_column(String(80), nullable=False, default="", server_default="")      # e.g. "Class 3", for the SLC
    # leaving (Phase 1d): the date, why, and what the certificate says
    left_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    leaving_reason: Mapped[str] = mapped_column(String(200), nullable=False, default="", server_default="")
    conduct: Mapped[str] = mapped_column(String(40), nullable=False, default="", server_default="")
    last_exam: Mapped[str] = mapped_column(String(150), nullable=False, default="", server_default="")

    family_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("families.id", ondelete="RESTRICT"), nullable=False, index=True)
    campus_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("campuses.id", ondelete="RESTRICT"), nullable=False, index=True)
    section_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sections.id", ondelete="RESTRICT"), nullable=True, index=True)
    roll_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    family: Mapped[Family] = relationship(back_populates="students", lazy="selectin")


class AdmissionCounter(Base):
    """The last serial given for each session year (one serial for the whole school)."""
    __tablename__ = "admission_counters"

    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


CONDUCTS = ("Excellent", "Very good", "Good", "Satisfactory")
REASONS = ("Completed school", "Moving to another school", "Family moving to another city", "Parent's job transfer", "Financial reasons", "Long absence")


class CertKind:
    SLC = "SLC"          # School Leaving Certificate
    CC = "CC"            # Character Certificate
    LABELS = {SLC: "School Leaving Certificate", CC: "Character Certificate"}


class Certificate(IdMixin, TimeMixin, Base):
    """One certificate given to a student. What it says is kept as issued (data), so a reprint says the same.
    Serial: SLC-2026-0001 / CC-2026-0001 (by the session's start year). A reprint keeps the serial, marked Duplicate."""
    __tablename__ = "certificates"
    __table_args__ = (UniqueConstraint("kind", "year", "number", name="uq_certificates_kind_year_number"),
                      CheckConstraint("kind IN ('SLC', 'CC')", name="kind"))

    kind: Mapped[str] = mapped_column(String(4), nullable=False)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    serial: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    student_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"), nullable=False, index=True)
    issued_on: Mapped[date] = mapped_column(Date, nullable=False)
    issued_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    data: Mapped[dict] = mapped_column(JSONB, nullable=False)
    verify_code: Mapped[str] = mapped_column(String(24), nullable=False, unique=True)
    prints: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class CertCounter(Base):
    __tablename__ = "certificate_counters"

    kind: Mapped[str] = mapped_column(String(4), primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
