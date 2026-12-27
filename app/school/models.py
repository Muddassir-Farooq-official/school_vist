"""The school's shape (Phase 0c): the school, sessions, the class ladder, groups, subjects and sections.
Owner's decisions (December 2026): each school types its own class names; groups come from a ready-made list the school
edits; subjects carry total and pass marks and an optional practical part; sections are letters A, B, C; only school
admins change setup. One system is one campus (owner's decision, December 2026: each campus gets its own system)."""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimeMixin

# What a class is, so later parts know it: board exams for Class 9 to 12, Cambridge for O and A Level, merit lists for
# Class 11 (HSSC1). The school's own name for it ("Class Nine", "IX") is free text.
STAGES = {
    "EARLY": "Early years (Playgroup, Nursery, Prep, KG, Montessori)",
    "PRIMARY": "Primary (Class 1 to 5)",
    "MIDDLE": "Middle (Class 6 to 8)",
    "SSC1": "Class 9 (SSC Part I)",
    "SSC2": "Class 10 (SSC Part II, Matric)",
    "HSSC1": "Class 11 (HSSC Part I, first year)",
    "HSSC2": "Class 12 (HSSC Part II, second year)",
    "O_LEVEL": "O Level",
    "AS_LEVEL": "AS Level",
    "A2_LEVEL": "A2 Level",
}
SUGGESTED_GROUPS = {
    "SSC1": ["Science", "Arts", "Computer Science"], "SSC2": ["Science", "Arts", "Computer Science"],
    "HSSC1": ["Pre-Medical", "Pre-Engineering", "ICS", "I.Com", "FA"], "HSSC2": ["Pre-Medical", "Pre-Engineering", "ICS", "I.Com", "FA"],
}


class School(TimeMixin, Base):
    """One row: this portal's school."""
    __tablename__ = "school"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    short_name: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    registration_no: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    board: Mapped[str] = mapped_column(String(120), nullable=False, default="")          # BISE Abbottabad, FBISE, Cambridge ...
    address: Mapped[str] = mapped_column(String(250), nullable=False, default="")
    city: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    phone: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    email: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    website: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    principal_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    logo: Mapped[str] = mapped_column(String(80), nullable=False, default="", server_default="")   # file in <storage>/branding/
    brand_color: Mapped[str] = mapped_column(String(7), nullable=False, default="", server_default="")    # #1d4ed8; empty = the logo's colour
    students_sign_in: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")   # each school decides
    __table_args__ = (CheckConstraint("id = 1", name="one_row"),)


class Session(IdMixin, TimeMixin, Base):
    """A school year, with the dates the school chose. Exactly one is current."""
    __tablename__ = "sessions"
    __table_args__ = (CheckConstraint("ends_on > starts_on", name="dates"),
                      Index("uq_sessions_one_current", "is_current", unique=True, postgresql_where=text("is_current")))

    name: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)          # 2026-27
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date] = mapped_column(Date, nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class SchoolClass(IdMixin, TimeMixin, Base):
    """A step on the ladder. Students move to next_class at promotion; none = they finish school after it."""
    __tablename__ = "classes"

    name: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    stage: Mapped[str] = mapped_column(String(10), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_class_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("classes.id", ondelete="SET NULL"), nullable=True)


class ClassGroup(IdMixin, Base):
    __tablename__ = "class_groups"
    __table_args__ = (UniqueConstraint("class_id", "name", name="uq_class_groups_class_name"),)

    class_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(40), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class SubjectCatalog(IdMixin, Base):
    """A subject entered once for the whole school, with a short code (as vist_lms's course catalog), then placed into
    classes (Subject): English, ENG. Renaming it renames it in every class."""
    __tablename__ = "subject_catalog"

    code: Mapped[str] = mapped_column(String(12), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Subject(IdMixin, Base):
    """A catalog subject placed in a class (to every group, or one group), with that class's marks. practical_marks is
    part of total_marks (theory = the rest); name is the catalog's name."""
    __tablename__ = "subjects"
    __table_args__ = (UniqueConstraint("class_id", "group_id", "name", name="uq_subjects_class_group_name", postgresql_nulls_not_distinct=True),
                      CheckConstraint("pass_marks >= 0 AND pass_marks <= total_marks", name="pass_marks"),
                      CheckConstraint("practical_marks >= 0 AND practical_marks < total_marks", name="practical_marks"))

    class_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), nullable=False, index=True)
    group_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("class_groups.id", ondelete="CASCADE"), nullable=True)
    catalog_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subject_catalog.id", ondelete="RESTRICT"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    total_marks: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    pass_marks: Mapped[int] = mapped_column(Integer, nullable=False, default=33)
    practical_marks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Section(IdMixin, TimeMixin, Base):
    """Class 5-A in a session. Students belong to a section (Phase 1)."""
    __tablename__ = "sections"
    __table_args__ = (UniqueConstraint("session_id", "class_id", "group_id", "letter", name="uq_sections_place",
                                       postgresql_nulls_not_distinct=True),
                      CheckConstraint("letter ~ '^[A-Z]$'", name="letter"))

    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    class_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("classes.id", ondelete="RESTRICT"), nullable=False, index=True)
    group_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("class_groups.id", ondelete="RESTRICT"), nullable=True)
    letter: Mapped[str] = mapped_column(String(1), nullable=False)
    capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    room: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    class_teacher_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)   # takes the roll call (7.0)
