"""Who a notice reaches, what each person sees, and sending push notifications to their devices."""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import date, datetime, timezone

import httpx
from sqlalchemy import and_, false, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import totp
from app.auth.models import Role, User
from app.messages import webpush
from app.messages.models import Kind, Notice, PushDevice, PushKey, To
from app.school.models import Section
from app.students import service as sv
from app.students.models import Family, Status, Student

log = logging.getLogger("school.push")


# ------------------------------------------------------------------ who sees what
async def my_children(db: AsyncSession, user: User) -> list[Student]:
    fams = (await db.execute(select(Family.id).where(Family.parent_user_id == user.id))).scalars().all()
    q = select(Student).where(Student.status == Status.ACTIVE, or_(Student.user_id == user.id, Student.family_id.in_(fams) if fams else false()))
    return list((await db.execute(q)).scalars())


async def visible(db: AsyncSession, user: User):
    """A condition on Notice: the notices this person can see."""
    roles = set(user.role_codes)
    conds = []
    staff = roles & {Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.ACCOUNTS, Role.TEACHER}
    if staff:
        conds.append(and_(Notice.to_staff.is_(true()), Notice.audience == To.SCHOOL))
        scope = sv.campus_scope(user)
        if scope:
            conds.append(and_(Notice.to_staff.is_(true()), Notice.audience == To.CAMPUS, Notice.target_id.in_(scope)))
        elif scope is None:
            conds.append(and_(Notice.to_staff.is_(true()), Notice.audience == To.CAMPUS))
    kids = await my_children(db, user)
    if kids:
        secs = [k.section_id for k in kids if k.section_id]
        classes = list((await db.execute(select(Section.class_id).where(Section.id.in_(secs)))).scalars()) if secs else []
        parent = Notice.to_parents.is_(true())
        conds += [and_(parent, Notice.audience == To.SCHOOL),
                  and_(parent, Notice.audience == To.CAMPUS, Notice.target_id.in_({k.campus_id for k in kids})),
                  and_(parent, Notice.audience == To.FAMILY, Notice.target_id.in_({k.family_id for k in kids}))]
        if secs:
            conds.append(and_(parent, Notice.audience == To.SECTION, Notice.target_id.in_(secs)))
        if classes:
            conds.append(and_(parent, Notice.audience == To.CLASS, Notice.target_id.in_(classes)))
    if Role.ADMIN in roles or Role.PRINCIPAL in roles:
        conds.append(Notice.created_by == user.id)
    return or_(*conds) if conds else false()


async def recipients(db: AsyncSession, n: Notice) -> list[uuid.UUID]:
    """The user ids a notice is pushed to."""
    users: set[uuid.UUID] = set()
    if n.to_parents:
        q = select(Student.family_id, Student.user_id).where(Student.status == Status.ACTIVE)
        if n.audience == To.CAMPUS:
            q = q.where(Student.campus_id == n.target_id)
        elif n.audience == To.SECTION:
            q = q.where(Student.section_id == n.target_id)
        elif n.audience == To.CLASS:
            q = q.where(Student.section_id.in_(select(Section.id).where(Section.class_id == n.target_id)))
        elif n.audience == To.FAMILY:
            q = q.where(Student.family_id == n.target_id)
        rows = (await db.execute(q)).all()
        fams = {f for f, _ in rows}
        users |= {u for _, u in rows if u}
        if fams:
            users |= {p for p in (await db.execute(select(Family.parent_user_id).where(Family.id.in_(fams)))).scalars() if p}
    if n.to_staff and n.audience in (To.SCHOOL, To.CAMPUS):
        from app.auth.models import UserRole
        staff_roles = (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.ACCOUNTS, Role.TEACHER)
        users |= set((await db.execute(select(UserRole.user_id).where(UserRole.role.in_(staff_roles)))).scalars())
    return list(users)


# ------------------------------------------------------------------ push
async def keys(db: AsyncSession) -> PushKey:
    k = await db.get(PushKey, 1)
    if k is None:
        pem, pub = webpush.new_keys()
        k = PushKey(id=1, private_sealed=totp.seal(pem), public_b64=pub)
        db.add(k)
        await db.flush()
    return k


def _send_all(devices: list[tuple[str, str, str]], data: bytes, pem: str, pub: str) -> tuple[int, list[str]]:
    ok, gone = 0, []
    with httpx.Client(timeout=10) as http:
        for endpoint, p256dh, auth in devices:
            try:
                r = http.post(endpoint, content=webpush.encrypt(data, p256dh, auth), headers=webpush.headers(endpoint, pem, pub))
                if r.status_code in (404, 410):
                    gone.append(endpoint)                     # the browser dropped the subscription
                elif r.status_code < 300:
                    ok += 1
                else:
                    log.warning("push refused (%s) by %s", r.status_code, endpoint.split("/")[2])
            except Exception as e:                              # a push service is down: the notice is still in the portal
                log.warning("push failed: %s", e)
    return ok, gone


async def push(db: AsyncSession, user_ids: list[uuid.UUID], title: str, body: str, url: str) -> int:
    """Sends in the background after the request; returns how many devices it will go to."""
    if not user_ids:
        return 0
    rows = (await db.execute(select(PushDevice.endpoint, PushDevice.p256dh, PushDevice.auth).where(PushDevice.user_id.in_(user_ids)))).all()
    if not rows:
        return 0
    k = await keys(db)
    pem, pub = totp.unseal(k.private_sealed), k.public_b64
    data = webpush.message(title, body, url)
    devices = [(r[0], r[1], r[2]) for r in rows]

    async def run() -> None:
        ok, gone = await asyncio.to_thread(_send_all, devices, data, pem, pub)
        if gone or ok:
            from sqlalchemy import delete, update

            from app.core.db import SessionLocal
            async with SessionLocal() as s:
                if gone:
                    await s.execute(delete(PushDevice).where(PushDevice.endpoint.in_(gone)))
                await s.execute(update(PushDevice).where(PushDevice.endpoint.in_([d[0] for d in devices if d[0] not in gone]))
                                .values(last_ok_at=datetime.now(timezone.utc)))
                await s.commit()
    asyncio.get_running_loop().create_task(run())
    return len(devices)


async def send(db: AsyncSession, n: Notice) -> int:
    db.add(n)
    await db.flush()
    n.pushed = await push(db, await recipients(db, n), n.title, n.body, n.link or f"/messages#{n.id}")
    return n.pushed


# ------------------------------------------------------------------ automatic notices
async def absence_notices(db: AsyncSession, kids: list[Student], on: date) -> int:
    sent = 0
    for s in kids:
        n = Notice(kind=Kind.ABSENT, title=f"{s.full_name} is absent today", audience=To.FAMILY, target_id=s.family_id, student_id=s.id, to_parents=True,
                   body=f"{s.full_name} ({s.admission_no}) was marked absent on {on.strftime('%d/%m/%Y')}. If this is a mistake, please tell the school office.",
                   link="/home")
        await send(db, n)
        sent += 1
    return sent
