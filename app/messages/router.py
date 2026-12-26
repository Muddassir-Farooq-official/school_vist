"""Messages over the API: the inbox, writing a notice, fee reminders, and devices for push notifications."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth.models import Role, User
from app.core.db import get_db
from app.core.deps import ready_user, require
from app.core.errors import NotFound, ValidationFailed
from app.messages import service as ms
from app.messages.models import Kind, Notice, NoticeRead, PushDevice, To
from app.school.models import Campus, ClassGroup, SchoolClass, Section, Session
from app.students import service as sv
from app.students.models import Family, Student

router = APIRouter(prefix="/api/v1/messages", tags=["messages"])
WRITERS = (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD)
writer = require(*WRITERS)
office = require(Role.ADMIN, Role.ACCOUNTS)


def _out(n: Notice, read: bool, who: str = "") -> dict:
    return {"id": str(n.id), "kind": n.kind, "kind_label": Kind.LABELS[n.kind], "title": n.title, "body": n.body, "audience": n.audience,
            "audience_label": To.LABELS[n.audience], "link": n.link, "at": n.created_at.isoformat(), "read": read, "from": who, "pushed": n.pushed}


@router.get("", summary="My notices, newest first, with the unread ones marked")
async def inbox(page: int = 1, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    cond = await ms.visible(db, user)
    size = 30
    total = (await db.execute(select(func.count()).select_from(Notice).where(cond))).scalar_one()
    rows = (await db.execute(select(Notice).where(cond).order_by(Notice.created_at.desc()).offset((max(page, 1) - 1) * size).limit(size))).scalars().all()
    read = set((await db.execute(select(NoticeRead.notice_id).where(NoticeRead.user_id == user.id, NoticeRead.notice_id.in_([n.id for n in rows] or [uuid.UUID(int=0)])))).scalars())
    names = {u.id: u.full_name for u in (await db.execute(select(User).where(User.id.in_({n.created_by for n in rows if n.created_by} or {uuid.UUID(int=0)})))).scalars()}
    unread = await unread_count(db, user)
    return {"total": total, "unread": unread, "items": [_out(n, n.id in read or n.created_by == user.id, (names.get(n.created_by, "The school") if n.created_by else "The school")) for n in rows],
            "can_write": bool(set(WRITERS) & set(user.role_codes)), "can_remind": bool({Role.ADMIN, Role.ACCOUNTS} & set(user.role_codes))}


async def unread_count(db: AsyncSession, user: User) -> int:
    cond = await ms.visible(db, user)
    q = select(func.count()).select_from(Notice).where(cond, Notice.created_by.is_distinct_from(user.id),
                                                       ~Notice.id.in_(select(NoticeRead.notice_id).where(NoticeRead.user_id == user.id)))
    return (await db.execute(q)).scalar_one()


@router.get("/unread", summary="How many notices I have not read (for the bell)")
async def unread(db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    return {"unread": await unread_count(db, user)}


class ReadIn(BaseModel):
    ids: list[uuid.UUID] = Field(max_length=200)


@router.post("/read", summary="Mark notices as read")
async def mark_read(body: ReadIn, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    cond = await ms.visible(db, user)
    mine = set((await db.execute(select(Notice.id).where(cond, Notice.id.in_(body.ids or [uuid.UUID(int=0)])))).scalars())
    have = set((await db.execute(select(NoticeRead.notice_id).where(NoticeRead.user_id == user.id, NoticeRead.notice_id.in_(mine or {uuid.UUID(int=0)})))).scalars())
    for i in mine - have:
        db.add(NoticeRead(notice_id=i, user_id=user.id))
    return {"read": len(mine - have)}


# ------------------------------------------------------------------ writing
@router.get("/options", summary="Where a notice can be sent")
async def options(db: AsyncSession = Depends(get_db), user: User = Depends(writer)) -> dict:
    scope = sv.campus_scope(user)
    cur = (await db.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    campuses = [c for c in (await db.execute(select(Campus).where(Campus.is_active).order_by(Campus.position))).scalars() if scope is None or c.id in scope]
    classes = (await db.execute(select(SchoolClass).order_by(SchoolClass.position))).scalars().all()
    secs = (await db.execute(select(Section, SchoolClass, ClassGroup, Campus).join(SchoolClass, SchoolClass.id == Section.class_id)
                             .outerjoin(ClassGroup, ClassGroup.id == Section.group_id).join(Campus, Campus.id == Section.campus_id)
                             .where(Section.session_id == (cur.id if cur else uuid.UUID(int=0))).order_by(SchoolClass.position, Section.letter))).all()
    return {"audiences": To.LABELS if scope is None else {k: v for k, v in To.LABELS.items() if k != To.SCHOOL},
            "campuses": [{"id": str(c.id), "name": c.name} for c in campuses], "classes": [{"id": str(c.id), "name": c.name} for c in classes],
            "sections": [{"id": str(s.id), "name": f"{c.name}{' ' + g.name if g else ''} - {s.letter}" + (f" · {cp.name}" if len(campuses) > 1 else "")}
                         for s, c, g, cp in secs if scope is None or s.campus_id in scope]}


class NoticeIn(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    body: str = Field(default="", max_length=4000)
    audience: str
    target_id: uuid.UUID | None = None
    admission_no: str = Field(default="", max_length=20)          # FAMILY: the family of this student
    to_parents: bool = True
    to_staff: bool = False


@router.post("", status_code=201, summary="Send a notice (parents get it in the portal and as a push notification)")
async def write(body: NoticeIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(writer)) -> dict:
    if body.audience not in To.ALL:
        raise ValidationFailed("Choose who the notice is for.")
    if not (body.to_parents or body.to_staff):
        raise ValidationFailed("Choose parents, staff or both.")
    scope = sv.campus_scope(user)
    target, where = body.target_id, To.LABELS[body.audience]
    if body.audience == To.SCHOOL:
        if scope is not None:
            raise ValidationFailed("A campus head sends to their campus, a class or a section.")
        target = None
    elif body.audience == To.FAMILY:
        s = (await db.execute(select(Student).where(Student.admission_no == sv.clean(body.admission_no)))).scalar_one_or_none()
        if s is None or not sv.in_scope(user, s.campus_id):
            raise ValidationFailed("Write the admission number of a student of that family.")
        target, fam = s.family_id, await db.get(Family, s.family_id)
        where = f"the family of {fam.father_name if fam else s.full_name}"
    else:
        if target is None:
            raise ValidationFailed("Choose the " + body.audience.lower() + ".")
        if body.audience == To.CAMPUS:
            c = await db.get(Campus, target)
            if c is None or not sv.in_scope(user, c.id):
                raise NotFound("That campus is not there.")
            where = c.name
        elif body.audience == To.SECTION:
            sec = await db.get(Section, target)
            if sec is None or not sv.in_scope(user, sec.campus_id):
                raise NotFound("That section is not there.")
            cl = await db.get(SchoolClass, sec.class_id)
            where = f"{cl.name if cl else ''} {sec.letter}"
        elif body.audience == To.CLASS:
            cl = await db.get(SchoolClass, target)
            if cl is None:
                raise NotFound("That class is not there.")
            where = cl.name
    if body.to_staff and body.audience not in (To.SCHOOL, To.CAMPUS):
        raise ValidationFailed("Staff get notices for the whole school or a campus.")
    n = Notice(kind=Kind.NOTICE, title=sv.clean(body.title), body=body.body.strip(), audience=body.audience, target_id=target,
               to_parents=body.to_parents, to_staff=body.to_staff, created_by=user.id)
    devices = await ms.send(db, n)
    await record(db, "messages.notice", actor=user, entity_type="notice", entity_id=str(n.id), request=request,
                 summary=f"Notice to {where}: {n.title}")
    return {"id": str(n.id), "pushed": devices, "people": len(await ms.recipients(db, n))}


class RemindIn(BaseModel):
    student_ids: list[uuid.UUID] = Field(default_factory=list, max_length=2000)   # empty = every family with a challan past its due date


@router.post("/fee-reminders", summary="Remind the families of students with a challan past its due date (one notice per family)")
async def fee_reminders(body: RemindIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(office)) -> dict:
    from app.fees.payments import defaulters
    d = await defaulters(None, "", db, user)
    items = [i for i in d["items"] if not body.student_ids or uuid.UUID(i["student_id"]) in set(body.student_ids)]
    fams: dict[uuid.UUID, list[dict]] = {}
    for i in items:
        s = await db.get(Student, uuid.UUID(i["student_id"]))
        if s is not None:
            fams.setdefault(s.family_id, []).append(i)
    devices = 0
    for fam_id, rows in fams.items():
        total = sum(r["owed"] for r in rows)
        lines = "\n".join(f"{r['student']} ({r['class']}): Rs {r['owed']:,} on challan {r['challan']}, due {r['due_on'][8:10]}/{r['due_on'][5:7]}/{r['due_on'][:4]}"
                          for r in rows)
        n = Notice(kind=Kind.FEE, title=f"Fee reminder: Rs {total:,} is due", audience=To.FAMILY, target_id=fam_id, to_parents=True, created_by=user.id,
                   body=f"{lines}\n\nA late fine is added for each day after the due date. Please pay at the school or at the bank; the challan can be printed from the home page.",
                   link="/home")
        devices += await ms.send(db, n)
    await record(db, "messages.fee_reminders", actor=user, entity_type="notice", entity_id="", request=request,
                 summary=f"Fee reminders sent to {len(fams)} families")
    return {"families": len(fams), "pushed": devices}


# ------------------------------------------------------------------ push devices
@router.get("/push-key", summary="The public key a browser needs to ask for push notifications")
async def push_key(db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    return {"key": (await ms.keys(db)).public_b64}


class DeviceIn(BaseModel):
    endpoint: str = Field(min_length=10, max_length=800, pattern=r"^https://")
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=80)


@router.post("/devices", summary="This phone or computer wants push notifications")
async def add_device(body: DeviceIn, request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    from app.audit.service import device_of
    d = (await db.execute(select(PushDevice).where(PushDevice.endpoint == body.endpoint))).scalar_one_or_none()
    if d is None:
        db.add(PushDevice(user_id=user.id, endpoint=body.endpoint, p256dh=body.p256dh, auth=body.auth, device=device_of(request.headers.get("user-agent", ""))[:160]))
    else:
        d.user_id, d.p256dh, d.auth = user.id, body.p256dh, body.auth
    return {"ok": True}


class GoneIn(BaseModel):
    endpoint: str = Field(max_length=800)


@router.post("/devices/remove", summary="Stop push notifications on this phone or computer")
async def remove_device(body: GoneIn, db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    await db.execute(delete(PushDevice).where(PushDevice.endpoint == body.endpoint, PushDevice.user_id == user.id))
    return {"ok": True}


@router.post("/devices/test", summary="Send a test notification to my own devices")
async def test_device(db: AsyncSession = Depends(get_db), user: User = Depends(ready_user)) -> dict:
    n = await ms.push(db, [user.id], "Notifications are on", "This is how the school's messages will reach you.", "/messages")
    return {"devices": n}
