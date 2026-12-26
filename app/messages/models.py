"""Messages (Phase 3b). Owner's decisions (December 2026): parents are told in the portal (free) and by push notifications on
their phone or computer (the portal installed as an app, or in the browser); no SMS or WhatsApp for now.
- notices from the office to the whole school, a campus, a class, a section or one family (parents, and staff if chosen)
- automatic notices: a child marked absent today, and fee reminders to families with unpaid challans
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin


class To:
    SCHOOL = "SCHOOL"
    CAMPUS = "CAMPUS"
    CLASS = "CLASS"
    SECTION = "SECTION"
    FAMILY = "FAMILY"
    ALL = (SCHOOL, CAMPUS, CLASS, SECTION, FAMILY)
    LABELS = {SCHOOL: "The whole school", CAMPUS: "A campus", CLASS: "A class", SECTION: "A section", FAMILY: "One family"}


class Kind:
    NOTICE = "NOTICE"
    ABSENT = "ABSENT"
    FEE = "FEE"
    ALL = (NOTICE, ABSENT, FEE)
    LABELS = {NOTICE: "Notice", ABSENT: "Absent", FEE: "Fee reminder"}


class Notice(IdMixin, Base):
    __tablename__ = "notices"
    __table_args__ = (CheckConstraint("audience IN ('SCHOOL', 'CAMPUS', 'CLASS', 'SECTION', 'FAMILY')", name="audience"),
                      CheckConstraint("kind IN ('NOTICE', 'ABSENT', 'FEE')", name="kind"),
                      Index("ix_notices_target", "audience", "target_id"))

    kind: Mapped[str] = mapped_column(String(8), nullable=False, default=Kind.NOTICE)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    audience: Mapped[str] = mapped_column(String(8), nullable=False)
    target_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)          # campus / class / section / family id
    to_parents: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    to_staff: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    student_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=True)   # an absence or a fee notice is about one child
    link: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)
    pushed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)        # how many devices it was sent to


class NoticeRead(Base):
    __tablename__ = "notice_reads"

    notice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("notices.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class PushDevice(IdMixin, Base):
    """A phone or computer that asked for push notifications (Web Push)."""
    __tablename__ = "push_devices"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    endpoint: Mapped[str] = mapped_column(String(800), nullable=False, unique=True)
    p256dh: Mapped[str] = mapped_column(String(200), nullable=False)
    auth: Mapped[str] = mapped_column(String(80), nullable=False)
    device: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PushKey(Base):
    """One row: this school's VAPID key pair (made the first time it is needed; the private half sealed)."""
    __tablename__ = "push_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    private_sealed: Mapped[str] = mapped_column(Text, nullable=False)
    public_b64: Mapped[str] = mapped_column(String(120), nullable=False)
