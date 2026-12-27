"""Access control (11.8): custom office roles, the people in them, one person's own access, and every change."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin


class OfficeRole(IdMixin, Base):
    """A role the school makes (e.g. Fee clerk): the areas it gives, each at view or change."""
    __tablename__ = "access_roles"

    name: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    description: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    areas: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)          # {"fees": "change", "students": "view"}
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class OfficeRoleMember(Base):
    __tablename__ = "access_role_members"

    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("access_roles.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)


class PersonAccess(Base):
    """One person's own access to an area, above or instead of their roles: view, change, or none (taken away)."""
    __tablename__ = "access_person"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    area: Mapped[str] = mapped_column(String(30), primary_key=True)
    level: Mapped[str] = mapped_column(String(10), nullable=False)                     # view / change / none
    until: Mapped[date | None] = mapped_column(Date, nullable=True)                    # empty = until changed
    note: Mapped[str] = mapped_column(String(200), nullable=False, default="")


class AccessChange(IdMixin, Base):
    """Every access change, with what was there before, so it can be put back (History → Undo)."""
    __tablename__ = "access_changes"

    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)                     # role / members / person
    target: Mapped[str] = mapped_column(String(60), nullable=False)                   # the role's or person's id
    before: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    after: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
