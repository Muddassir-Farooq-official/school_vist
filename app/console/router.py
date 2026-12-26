"""What the owner console (in vist_lms) asks this school, with the key `sites`/`school_site.sh console-link` made
(header X-Console-Token). A wrong or missing key gets 404, so the addresses are not even seen to exist.

The console reaches a school at its internal address (http://127.0.0.1:<port> on the server), never through the internet."""
from __future__ import annotations

import hmac
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.audit.service import record
from app.auth.models import Role, User, UserRole
from app.backups.models import BackupRun, Heartbeat, ServerJob
from app.auth.usernames import normalize
from app.console import licence as lic
from app.console.models import Licence
from app.core.config import settings
from app.core.db import get_db
from app.core.deps import optional_user
from app.core.security import hash_password, password_problem

ROOT = Path(__file__).resolve().parents[2]
BY = "Owner console"

# The school's parts, for the console's plans (it lists what each plan includes).
CATALOG = [
    ("setup", "School setup", "Campuses, sessions, classes, groups, subjects and sections."),
    ("admissions", "Admissions", "Admission form, entry test, interview, Class 11 merit list."),
    ("students", "Students and families", "Student records, families and siblings, leaving certificates."),
    ("fees", "Fees", "Monthly family vouchers, discounts, fines, counter and bank challan payments."),
    ("attendance", "Attendance", "Roll call, absent SMS, leave, staff attendance."),
    ("timetable", "Timetable and diary", "Timetable, substitutes, diary and homework."),
    ("exams", "Exams and results", "Marks, report cards, promotion, board and Cambridge results."),
    ("payroll", "Staff and payroll", "Staff records, leave, salaries and payslips."),
    ("messages", "Communication", "SMS and WhatsApp to parents, announcements, PTM."),
    ("reports", "Reports", "The principal's dashboard and printable lists."),
]


def console_only(x_console_token: str | None = Header(default=None)) -> None:
    want = settings.console_token or ""
    if len(want) < 32 or not x_console_token or not hmac.compare_digest(x_console_token.encode(), want.encode()):
        raise HTTPException(status_code=404, detail="Not Found")


internal = APIRouter(prefix="/internal/console", include_in_schema=False, dependencies=[Depends(console_only)])
public = APIRouter(prefix="/api/v1/licence", tags=["licence"])


def _version() -> tuple[str, dict]:
    v = json.loads((ROOT / "app" / "releases.json").read_text(encoding="utf-8"))[0]["version"]
    try:
        build = json.loads((ROOT / "app" / "build_info.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        build = {}
    return v, build


async def _admins(db: AsyncSession) -> list[User]:
    q = select(User).join(UserRole, UserRole.user_id == User.id).where(UserRole.role == Role.ADMIN).distinct().order_by(User.username)
    return list((await db.execute(q)).scalars().all())


async def _count_role(db: AsyncSession, roles: tuple[str, ...]) -> int:
    q = select(func.count(distinct(UserRole.user_id))).join(User, User.id == UserRole.user_id).where(UserRole.role.in_(roles), User.is_active)
    return (await db.execute(q)).scalar_one()


def _run(r: BackupRun | None) -> dict | None:
    return None if r is None else {"kind": r.kind, "ok": r.ok, "finished_at": r.finished_at.isoformat(), "detail": r.detail,
                                   "db_bytes": r.db_bytes, "files_bytes": r.files_bytes, "remote_bytes": r.remote_bytes}


async def _backups(db: AsyncSession) -> dict:
    async def one(*where):
        return (await db.execute(select(BackupRun).where(*where).order_by(BackupRun.finished_at.desc()).limit(1))).scalar_one_or_none()

    month = datetime.now(timezone.utc) - timedelta(days=30)
    failed = (await db.execute(select(func.count()).select_from(BackupRun).where(BackupRun.ok.is_(False), BackupRun.finished_at > month))).scalar_one()
    jobs = (await db.execute(select(ServerJob).order_by(ServerJob.created_at.desc()).limit(5))).scalars().all()
    helper = await db.get(Heartbeat, "server-jobs")
    return {
        "backups": {"last": _run(await one(BackupRun.kind != "VERIFY")), "last_ok": _run(await one(BackupRun.kind != "VERIFY", BackupRun.ok.is_(True))),
                    "verify": _run(await one(BackupRun.kind == "VERIFY")), "failed_last_30_days": failed},
        "helper_last_seen": helper.last_seen_at.isoformat() if helper else None,
        "jobs": [{"id": str(j.id), "kind": j.kind, "status": j.status, "created_at": j.created_at.isoformat(),
                  "finished_at": j.finished_at.isoformat() if j.finished_at else None, "detail": j.detail} for j in jobs],
    }


@internal.get("/status")
async def status(db: AsyncSession = Depends(get_db)) -> dict:
    from app.school.router import overview

    version, build = _version()
    row = await db.get(Licence, 1)
    week = datetime.now(timezone.utc) - timedelta(days=7)
    signed_in = (await db.execute(select(func.count(distinct(AuditEvent.actor_user_id))).where(AuditEvent.action == "auth.sign_in",
                                                                                              AuditEvent.at >= week))).scalar_one()
    gaps = set((await overview(None, db, None))["missing_keys"])  # type: ignore[arg-type]           # the setup page's own list of what is missing
    steps = [("school", "School details"), ("campus", "Campuses"), ("session", "Current session"), ("classes", "Classes"),
             ("subjects", "Subjects"), ("sections", "Sections")]
    done = [{"key": k, "title": t, "done": k not in gaps, "text": ""} for k, t in steps]
    return {
        "now": datetime.now(timezone.utc).isoformat(), "institute_name": settings.institute_name, "public_url": settings.public_url,
        "kind": "school", "version": version, "commit": (build.get("commit") or "")[:12] or None, "built_at": build.get("built_at"),
        "counts": {"students": await _count_role(db, (Role.STUDENT,)),
                   "staff": await _count_role(db, (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.ACCOUNTS, Role.TEACHER)),
                   "users": (await db.execute(select(func.count()).select_from(User).where(User.is_active))).scalar_one(),
                   "signed_in_last_7_days": signed_in},
        **await _backups(db),
        "server": None,
        "licence": lic.out(row),
        "closure": None,
        "setup": {"done": sum(1 for s in done if s["done"]), "total": len(done), "steps": done},
    }


@internal.get("/catalog")
async def catalog() -> dict:
    return {"modules": [{"key": k, "label": label, "about": about} for k, label, about in CATALOG]}


class LicenceIn(BaseModel):
    customer_name: str | None = Field(default=None, max_length=160)
    plan_code: str | None = Field(default=None, max_length=40)
    plan_name: str | None = Field(default=None, max_length=80)
    modules: list[str] | None = None
    expires_on: date | None = None
    warn_days: int = Field(default=15, ge=0, le=90)
    grace_days: int = Field(default=0, ge=0, le=90)
    read_only: bool = False
    read_only_reason: str | None = Field(default=None, max_length=300)
    contact: str | None = Field(default=None, max_length=200)


@internal.put("/licence")
async def set_licence(body: LicenceIn, request: Request, db: AsyncSession = Depends(get_db)) -> dict:
    row = await db.get(Licence, 1)
    if row is None:
        row = Licence(id=1)
        db.add(row)
    for k, v in body.model_dump().items():
        setattr(row, k, v)
    row.updated_at = datetime.now(timezone.utc)
    await db.flush()
    await record(db, "console.licence", actor_name=BY, entity_type="licence", entity_id="1",
                 summary=f"Licence set by the owner: {body.plan_name or body.plan_code or 'no plan'}, ends {body.expires_on or 'never'}"
                         + (", read-only" if body.read_only else ""), request=request)
    lic.forget()
    return lic.out(row)


class JobIn(BaseModel):
    kind: str = Field(pattern="^(BACKUP_NOW|VERIFY)$")


@internal.post("/jobs")
async def ask_server(body: JobIn, request: Request, db: AsyncSession = Depends(get_db)) -> dict:
    """A backup now, or a restore test now: the server's helper does it within a minute. One of each kind at a time."""
    open_ = (await db.execute(select(ServerJob).where(ServerJob.kind == body.kind, ServerJob.status.in_(("PENDING", "RUNNING"))).limit(1))).scalar_one_or_none()
    if open_ is not None:
        return {"id": str(open_.id), "status": open_.status, "already": True}
    job = ServerJob(kind=body.kind, status="PENDING", detail="Asked for from the owner console.")
    db.add(job)
    await db.flush()
    await record(db, "console.job", actor_name=BY, entity_type="server_job", entity_id=str(job.id),
                 summary="Backup now asked for by the owner" if body.kind == "BACKUP_NOW" else "Restore test asked for by the owner", request=request)
    return {"id": str(job.id), "status": job.status, "already": False}


@internal.get("/admins")
async def admins(db: AsyncSession = Depends(get_db)) -> dict:
    return {"admins": [{"username": u.username, "active": u.is_active, "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
                        "two_step": u.two_factor_on, "must_change_password": u.must_change_password} for u in await _admins(db)]}


async def _admin(db: AsyncSession, username: str) -> User:
    name = normalize(username)
    for u in await _admins(db):
        if u.username == name:
            return u
    raise HTTPException(status_code=422, detail="No administrator with that username here.")


class PasswordIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=10, max_length=256)
    end_sessions: bool = True
    reset_two_step: bool = False


@internal.api_route("/admin-password", methods=["PUT", "POST"])            # the owner console sends PUT (as vist_lms takes it)
async def admin_password(body: PasswordIn, request: Request, db: AsyncSession = Depends(get_db)) -> dict:
    u = await _admin(db, body.username)
    problem = password_problem(body.password, username=u.username)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    u.password_hash, u.must_change_password, u.is_active = hash_password(body.password), True, True
    if body.end_sessions:
        u.token_version += 1
    if body.reset_two_step and u.two_factor is not None:
        await db.delete(u.two_factor)
    await record(db, "auth.password_reset", actor_name=BY, entity_type="user", entity_id=str(u.id),
                 summary=f"Password reset for {u.full_name} ({u.username}) by the owner" + (", two-step reset too" if body.reset_two_step else ""), request=request)
    return {"ok": True, "username": u.username}


class TwoStepIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)


@internal.post("/admin-two-step-reset")
async def admin_two_step(body: TwoStepIn, request: Request, db: AsyncSession = Depends(get_db)) -> dict:
    u = await _admin(db, body.username)
    was_on = u.two_factor_on
    if u.two_factor is not None:
        await db.delete(u.two_factor)
    u.token_version += 1
    await record(db, "auth.two_factor_reset", actor_name=BY, entity_type="user", entity_id=str(u.id),
                 summary=f"Two-step sign-in reset for {u.full_name} ({u.username}) by the owner", request=request)
    return {"ok": True, "username": u.username, "was_on": was_on}


@public.get("/banner", summary="The licence message school admins see at the top of each page (none for others)")
async def my_banner(request: Request, db: AsyncSession = Depends(get_db)) -> dict:
    user = await optional_user(request, db)
    if user is None or Role.ADMIN not in user.role_codes:
        return {"banner": None}
    return {"banner": lic.banner(await lic.current())}
