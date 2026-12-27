"""Finding or adding a catalog subject by name (School setup and the sample data add class subjects by name)."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.school.models import SubjectCatalog
from app.subjects.codes import make_code


async def catalog_for(db: AsyncSession, name: str) -> SubjectCatalog:
    c = (await db.execute(select(SubjectCatalog).where(func.lower(SubjectCatalog.name) == name.lower()))).scalar_one_or_none()
    if c is not None:
        return c
    taken = set((await db.execute(select(SubjectCatalog.code))).scalars())
    n = (await db.execute(select(func.count()).select_from(SubjectCatalog))).scalar_one()
    c = SubjectCatalog(code=make_code(name, taken), name=name, is_active=True, position=n)
    db.add(c)
    await db.flush()
    return c
