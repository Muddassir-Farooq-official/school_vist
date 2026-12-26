"""The licence the owner console sets for this school (one row)."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Licence(Base):
    __tablename__ = "licence"
    __table_args__ = (CheckConstraint("id = 1", name="one_row"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    customer_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    plan_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    plan_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    modules: Mapped[list | None] = mapped_column(JSONB, nullable=True)        # stored as sent; None = every module
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    warn_days: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    grace_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    read_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    read_only_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    contact: Mapped[str | None] = mapped_column(String(200), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
