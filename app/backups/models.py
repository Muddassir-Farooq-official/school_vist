"""What the server's backup script records (scripts/server/school_backup.sh), and what the owner console asks the server
to do. The web app never runs a backup itself: the server's helper (school_site.sh jobs, every minute) does."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class BackupRun(Base):
    """One backup (NIGHTLY, MANUAL) or restore test (VERIFY)."""

    __tablename__ = "backup_runs"
    __table_args__ = (Index("ix_backup_runs_finished", "finished_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    detail: Mapped[str | None] = mapped_column(String(500), nullable=True)
    db_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    files_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    remote_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    remote_objects: Mapped[int | None] = mapped_column(Integer, nullable=True)
    copies: Mapped[list | None] = mapped_column(JSONB, nullable=True)


class ServerJob(Base):
    """BACKUP_NOW or VERIFY, asked for from the owner console; picked up within a minute by the server's helper."""

    __tablename__ = "server_jobs"
    __table_args__ = (Index("ix_server_jobs_status", "status"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4, server_default=func.gen_random_uuid())
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="PENDING", server_default="PENDING")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    detail: Mapped[str | None] = mapped_column(String(500), nullable=True)


class Heartbeat(Base):
    """'The server's helper ran at …' (name 'server-jobs'), for the owner console."""

    __tablename__ = "heartbeats"

    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    detail: Mapped[str | None] = mapped_column(String(200), nullable=True)
