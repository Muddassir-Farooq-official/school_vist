"""The audit log, for school admins: newest first, filtered by what happened, who and when."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.audit.service import LABELS
from app.auth.models import Role, User
from app.core.config import settings
from app.core.db import get_db
from app.core.deps import require

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


@router.get("", summary="Audit events, newest first")
async def events(action: str | None = Query(None, max_length=60), who: str | None = Query(None, max_length=80),
                 day_from: date | None = None, day_to: date | None = None, page: int = Query(1, ge=1, le=10000),
                 size: int = Query(50, ge=10, le=200), db: AsyncSession = Depends(get_db), user: User = Depends(require(Role.ADMIN))) -> dict:
    tz = ZoneInfo(settings.institute_timezone)
    q = select(AuditEvent)
    if action:
        q = q.where(AuditEvent.action == action)
    if who:
        like = f"%{who.strip()}%"
        q = q.where(or_(AuditEvent.actor_name.ilike(like), AuditEvent.summary.ilike(like)))
    if day_from:
        q = q.where(AuditEvent.at >= datetime.combine(day_from, time.min, tz))
    if day_to:
        q = q.where(AuditEvent.at < datetime.combine(day_to + timedelta(days=1), time.min, tz))
    total = (await db.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    rows = (await db.execute(q.order_by(AuditEvent.at.desc()).offset((page - 1) * size).limit(size))).scalars().all()
    return {"total": total, "page": page, "size": size, "actions": [{"code": k, "label": v} for k, v in LABELS.items()],
            "items": [{"at": r.at.astimezone(tz).isoformat(), "action": r.action, "label": LABELS.get(r.action, r.action), "who": r.actor_name,
                       "summary": r.summary, "device": r.device, "ip": r.ip} for r in rows]}
