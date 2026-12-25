"""school_vist runs one product: the School & College edition (Playgroup to Class 12, Pakistani boards and Cambridge
O / A Level, and intermediate colleges). There is no university edition and no institute-type switch: school mode is
always on (app/school/service.school_mode).

The owner console can still set the product name shown on the sign-in page and in the menus. Stored as a row in
policy_settings:
    edition.product  the product's name, e.g. "VIST School"   (no row: no product name is shown)
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

KINDS = {"school": "School & College"}
_TTL = 30.0
_cache: tuple[float, dict] | None = None


async def get(session: AsyncSession, *, fresh: bool = False) -> dict:
    """{"kind": "school", "label": "School & College", "product": str, "locked": True}"""
    global _cache
    if _cache and not fresh and _cache[0] > time.monotonic():
        return dict(_cache[1])
    from app.policy.models import PolicySetting

    row = await session.get(PolicySetting, "edition.product")
    out = {"kind": "school", "label": KINDS["school"], "product": ((row.value if row else "") or "")[:60], "locked": True}
    _cache = (time.monotonic() + _TTL, out)
    return dict(out)


def cached() -> dict:
    """The last value read (for templates)."""
    return dict(_cache[1]) if _cache else {"kind": "school", "label": KINDS["school"], "product": "", "locked": True}


async def set_edition(session: AsyncSession, kind: str, product: str) -> dict:
    """Set the product name (the edition is always School & College)."""
    global _cache
    from app.policy.models import PolicySetting

    if kind not in KINDS:
        raise ValueError("school_vist has only the School & College edition.")
    now = datetime.now(timezone.utc)
    value = (product or "").strip()[:60]
    row = await session.get(PolicySetting, "edition.product")
    if not value:
        if row is not None:
            await session.delete(row)
    elif row is None:
        session.add(PolicySetting(key="edition.product", value=value, updated_by=None, updated_at=now))
    else:
        row.value, row.updated_at = value, now
    await session.flush()
    _cache = None
    return await get(session, fresh=True)
