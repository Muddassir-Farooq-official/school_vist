"""The school's own name and logo on every page (School setup → The school), as vist_lms shows the institute's."""
from __future__ import annotations

import time

from app.core.config import settings

_cache: dict = {"at": 0.0, "brand": None}
TTL = 30


def _initials(name: str) -> str:
    words = [w for w in name.replace("-", " ").split() if w[:1].isalpha()]
    return ("".join(w[0] for w in words[:2]) or "S").upper()


async def current() -> dict:
    if _cache["brand"] is not None and time.monotonic() - _cache["at"] < TTL:
        return _cache["brand"]
    from app.core.db import SessionLocal
    from app.school.models import School

    name, short, logo, ok = settings.institute_name or "School", "", "", True
    try:
        async with SessionLocal() as s:
            row = await s.get(School, 1)
            if row is not None:
                name, short, logo = row.name or name, row.short_name or "", row.logo or ""
    except Exception:            # the database is down: the page still shows, with the server's name (not kept)
        ok = False
    brand = {"name": name, "short_name": short or name, "initials": _initials(short or name), "has_logo": bool(logo),
             "logo_url": f"/school-logo?v={logo}" if logo else "", "is_demo": settings.demo_site, "theme_color": "#0b1f4d"}
    if ok:
        _cache.update(at=time.monotonic(), brand=brand)
    return brand


def forget() -> None:
    _cache.update(at=0.0, brand=None)
