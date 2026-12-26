"""The licence's state (owner's decision, December 2026): admins are warned from 15 days before the end date; after the
end date (plus the grace days the console sets, 0 for "at once") the portal is read-only: everything can be seen, nothing
new can be added until it is renewed."""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.core.config import settings

_cache: dict = {"at": 0.0, "row": None}
TTL = 30                                   # seconds; a licence the console just changed applies within half a minute


def today() -> date:
    return datetime.now(ZoneInfo(settings.institute_timezone)).date()


def state_of(row, on: date | None = None) -> dict:
    on = on or today()
    out = {"state": "ACTIVE", "days_left": None, "read_only_from": None}
    if row is None:
        return {**out, "set": False}
    if row.expires_on is not None:
        ro_from = row.expires_on + timedelta(days=row.grace_days + 1)
        out["read_only_from"] = ro_from.isoformat()
        if on >= ro_from:
            out["state"] = "READ_ONLY"
        elif on > row.expires_on:
            out["state"], out["days_left"] = "GRACE", (ro_from - on).days
        elif (row.expires_on - on).days <= row.warn_days:
            out["state"], out["days_left"] = "EXPIRING", (row.expires_on - on).days
    if row.read_only:
        out["state"] = "READ_ONLY"
    return {**out, "set": True}


def out(row) -> dict:
    st = state_of(row)
    if row is None:
        return {"set": False, "state": "ACTIVE", "days_left": None, "read_only_from": None}
    return {"set": True, "customer_name": row.customer_name, "plan_code": row.plan_code, "plan_name": row.plan_name, "modules": row.modules,
            "expires_on": row.expires_on.isoformat() if row.expires_on else None, "warn_days": row.warn_days, "grace_days": row.grace_days,
            "read_only": row.read_only, "read_only_reason": row.read_only_reason, "contact": row.contact, **{k: st[k] for k in ("state", "days_left", "read_only_from")}}


async def current():
    """The licence row, cached for TTL seconds (it is read on every change a person makes)."""
    if time.monotonic() - _cache["at"] < TTL:
        return _cache["row"]
    from app.console.models import Licence
    from app.core.db import SessionLocal

    async with SessionLocal() as s:
        row = await s.get(Licence, 1)
        if row is not None:
            s.expunge(row)
    _cache.update(at=time.monotonic(), row=row)
    return row


def forget() -> None:
    _cache.update(at=0.0, row=None)


def banner(row) -> dict | None:
    """What school admins see at the top of every page, or None."""
    st = state_of(row)
    contact = (row.contact if row else None) or "the system owner"
    end = row.expires_on.strftime("%d %b %Y") if row and row.expires_on else ""
    if st["state"] == "EXPIRING":
        n = st["days_left"]
        return {"tone": "warn", "text": f"The school's licence ends {'today' if n == 0 else f'in {n} day' + ('s' if n != 1 else '')} ({end}). Renew it with {contact} to keep using the portal."}
    if st["state"] == "GRACE":
        n = st["days_left"]
        return {"tone": "warn", "text": f"The school's licence ended on {end}. The portal becomes read-only in {n} day{'s' if n != 1 else ''}. Renew it with {contact}."}
    if st["state"] == "READ_ONLY":
        why = (row.read_only_reason if row and row.read_only else None) or f"The school's licence ended on {end}."
        return {"tone": "bad", "text": f"The portal is read-only: records can be seen, nothing new can be added. {why} Renew it with {contact}."}
    return None
