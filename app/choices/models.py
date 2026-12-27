"""Dropdown lists (11.6): ready-made lists the school admin can change; every box with a list also has "Other…"."""
from __future__ import annotations

from sqlalchemy import Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin


class ChoiceItem(IdMixin, Base):
    """One entry of a list the school changed. A list with no rows here is the ready-made one (lists.py)."""
    __tablename__ = "choice_items"
    __table_args__ = (UniqueConstraint("list_key", "value", name="uq_choice_items_list_value"),)

    list_key: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    value: Mapped[str] = mapped_column(String(120), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
