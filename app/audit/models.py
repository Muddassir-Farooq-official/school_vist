"""What happened, by whom, from which device: kept forever (owner's decision, December 2026), read by school admins."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin


class AuditEvent(IdMixin, Base):
    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_events_at", "at"), Index("ix_audit_events_action", "action"),
                      Index("ix_audit_events_actor_user_id", "actor_user_id"))

    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor_name: Mapped[str] = mapped_column(String(160), nullable=False, default="")   # as it was then: names change
    action: Mapped[str] = mapped_column(String(60), nullable=False)                     # e.g. auth.sign_in
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    summary: Mapped[str] = mapped_column(String(300), nullable=False, default="")      # one line a person reads
    ip: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    device: Mapped[str] = mapped_column(String(160), nullable=False, default="")       # browser and system, from the user agent
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
