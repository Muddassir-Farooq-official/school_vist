"""Dropdown lists over /api/v1/choices: every signed-in person reads them (to fill forms); a school admin changes them."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth.models import Role, User
from app.choices.lists import LISTS
from app.choices.models import ChoiceItem
from app.core.db import get_db
from app.core.deps import ready_user, require
from app.core.errors import NotFound, ValidationFailed
from app.students import service as sv

router = APIRouter(prefix="/api/v1/choices", tags=["dropdown lists"])


async def values_of(db: AsyncSession, keys: list[str]) -> dict[str, list[str]]:
    rows = (await db.execute(select(ChoiceItem).where(ChoiceItem.list_key.in_(keys)).order_by(ChoiceItem.list_key, ChoiceItem.position))).scalars().all()
    mine: dict[str, list[str]] = {}
    for r in rows:
        mine.setdefault(r.list_key, []).append(r.value)
    return {k: mine.get(k, list(LISTS[k]["values"])) for k in keys if k in LISTS}


@router.get("", summary="Some dropdown lists, to fill a form's boxes (?keys=religion,heard)")
async def lists(keys: str = "", db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    want = [k for k in keys.split(",") if k in LISTS] or list(LISTS)
    return {"lists": await values_of(db, want)}


@router.get("/all", summary="Every dropdown list, what it is for, and whether the school changed it")
async def all_lists(db: AsyncSession = Depends(get_db), user: User = Depends(require(Role.ADMIN, Role.PRINCIPAL))) -> dict:
    vals = await values_of(db, list(LISTS))
    custom = set((await db.execute(select(ChoiceItem.list_key).distinct())).scalars())
    return {"items": [{"key": k, "label": v["label"], "where": v["where"], "values": vals[k], "custom": k in custom, "ready_made": v["values"]} for k, v in LISTS.items()],
            "can_change": Role.ADMIN in user.role_codes}


class ListIn(BaseModel):
    values: list[str] = Field(min_length=1, max_length=80)


@router.put("/{key}", summary="Change a list (the whole list, in this order)")
async def set_list(key: str, body: ListIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require(Role.ADMIN))) -> dict:
    if key not in LISTS:
        raise NotFound("No such list.")
    seen: list[str] = []
    for v in body.values:
        t = sv.clean(v)
        if not t:
            continue
        if len(t) > 120:
            raise ValidationFailed("An entry is at most 120 letters.")
        if t.lower() not in (s.lower() for s in seen):
            seen.append(t)
    if not seen:
        raise ValidationFailed("Keep at least one entry.")
    await db.execute(delete(ChoiceItem).where(ChoiceItem.list_key == key))
    await db.flush()
    for i, t in enumerate(seen):
        db.add(ChoiceItem(list_key=key, value=t, position=i))
    await record(db, "choices.change", actor=user, entity_type="choices", entity_id=key, request=request, summary=f"Dropdown list {LISTS[key]['label']}: {len(seen)} entries")
    return {"values": seen}


@router.post("/{key}/reset", summary="Go back to the ready-made list")
async def reset_list(key: str, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(require(Role.ADMIN))) -> dict:
    if key not in LISTS:
        raise NotFound("No such list.")
    await db.execute(delete(ChoiceItem).where(ChoiceItem.list_key == key))
    await record(db, "choices.reset", actor=user, entity_type="choices", entity_id=key, request=request, summary=f"Dropdown list {LISTS[key]['label']}: back to the ready-made one")
    return {"values": list(LISTS[key]["values"])}
