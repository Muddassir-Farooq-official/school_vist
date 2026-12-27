"""People who sign in. A person can hold several roles (a teacher who is also a parent)."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, TimeMixin


class Role:
    ADMIN = "ADMIN"                  # school admin: setup, admissions, students, fees settings, staff, every report
    PRINCIPAL = "PRINCIPAL"          # dashboard, approvals, results, messages
    ACCOUNTS = "ACCOUNTS"            # vouchers, payments, concessions, defaulters, payroll
    TEACHER = "TEACHER"              # roll call, diary, marks, own timetable
    PARENT = "PARENT"                # every child in the family
    STUDENT = "STUDENT"              # own timetable, diary, results (when the school allows)

    ALL = (ADMIN, PRINCIPAL, ACCOUNTS, TEACHER, PARENT, STUDENT)
    LABELS = {ADMIN: "School admin", PRINCIPAL: "Principal", ACCOUNTS: "Accounts", TEACHER: "Teacher",
              PARENT: "Parent", STUDENT: "Student"}


class User(IdMixin, TimeMixin, Base):
    __tablename__ = "users"

    username: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)   # employee code, mobile 03001234567, admission no.
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)    # +1 signs the person out everywhere
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    shortcuts: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")   # menu slugs starred (My shortcuts)

    roles: Mapped[list["UserRole"]] = relationship(back_populates="user", cascade="all, delete-orphan", lazy="selectin")
    two_factor: Mapped["TwoFactor | None"] = relationship(cascade="all, delete-orphan", lazy="selectin", uselist=False)

    @property
    def two_factor_on(self) -> bool:
        return self.two_factor is not None and self.two_factor.enabled_at is not None

    @property
    def needs_two_factor(self) -> bool:
        """School admins must use two-step sign-in (owner's decision, December 2026)."""
        from app.core.config import settings

        return settings.two_factor_for_admins and Role.ADMIN in self.base_role_codes

    @property
    def base_role_codes(self) -> list[str]:
        """The built-in roles the person was given (never what Access control adds on one page)."""
        return sorted({r.role for r in self.roles})

    @property
    def role_codes(self) -> list[str]:
        """The built-in roles, and on the pages of an area Access control gave them, the role that does that work."""
        return sorted({r.role for r in self.roles} | set(getattr(self, "extra_roles", ())))


class TwoFactor(Base):
    """A person's authenticator app. School admins must have one (owner's decision, December 2026); if they lose the
    phone, the owner resets it (scripts/reset_two_factor.py, and the owner console)."""
    __tablename__ = "user_two_factor"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    secret_sealed: Mapped[str] = mapped_column(String(200), nullable=False)
    enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)   # None = being set up
    last_step: Mapped[int | None] = mapped_column(Integer, nullable=True)


class UserRole(IdMixin, Base):
    __tablename__ = "user_roles"
    __table_args__ = (UniqueConstraint("user_id", "role", name="uq_user_roles_user_role"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(20), nullable=False)

    user: Mapped[User] = relationship(back_populates="roles")
