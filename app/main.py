"""The school system (school_vist 4): one portal per school. Built from scratch in December 2026 for schools,
Intermediate colleges and O / A Level schools."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.audit.router import router as audit_router
from app.console import licence
from app.console.router import internal as console_internal
from app.console.router import public as licence_router
from app.auth.router import router as auth_router
from app.school.router import info as school_info_router
from app.school.router import router as setup_router
from app.students.router import router as students_router
from app.students.leaving import router as leaving_router
from app.students.upload import router as upload_router
from app.admissions.router import router as admissions_router
from app.core import errors, ratelimit
from app.core.config import settings
from app.core.db import SessionLocal
from app.web.home_api import router as home_router
from app.attendance.router import router as attendance_router
from app.exams.router import router as exams_router
from app.fees.challans import router as challans_router
from app.fees.charges import router as charges_router
from app.fees.refunds import router as refunds_router
from app.access.router import router as access_router
from app.auth.view_as import READ_ONLY_ALLOWED
from app.auth.view_as import router as view_as_router
from app.choices.router import router as choices_router
from app.timetable.router import router as timetable_router
from app.timetable.wizard import router as timetable_wizard_router
from app.staff.router import att as staff_att_router, router as staff_router
from app.payroll.router import router as payroll_router
from app.web.shortcuts import router as shortcuts_router
from app.subjects.router import router as subjects_router
from app.messages.router import router as messages_router
from app.fees.payments import router as payments_router
from app.fees.router import router as fees_router
from app.web.pages import router as pages_router

ROOT = Path(__file__).resolve().parents[1]
VERSION = json.loads((ROOT / "app" / "releases.json").read_text(encoding="utf-8"))[0]["version"]

app = FastAPI(title=settings.app_name, version=VERSION, docs_url=None if settings.is_production else "/docs", redoc_url=None)
errors.install(app)

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; "
       "connect-src 'self'; frame-ancestors 'self'; base-uri 'self'; form-action 'self'")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("Content-Security-Policy", CSP)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    if settings.cookie_secure:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response


# Read-only (the licence ended, or the owner switched it): every change is refused except signing in and out, a person's
# own password and two-step sign-in, and the owner console. Reading stays open.
READ_ONLY_OK = ("/api/v1/auth/", "/internal/console/")


@app.middleware("http")
async def school_brand(request: Request, call_next):
    """Pages carry the school's own name and logo (School setup); the API does not need them."""
    p = request.url.path
    if request.method == "GET" and not p.startswith(("/api/", "/internal/", "/static/", "/health/", "/school-logo")):
        from app.web import brand

        request.state.brand = await brand.current()
    return await call_next(request)


@app.middleware("http")
async def licence_read_only(request: Request, call_next):
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.url.path.startswith("/api/") and not request.url.path.startswith(READ_ONLY_OK):
        row = await licence.current()
        if licence.state_of(row)["state"] == "READ_ONLY":
            b = licence.banner(row) or {}
            return JSONResponse({"error": {"code": "READ_ONLY", "message": b.get("text", "The portal is read-only."), "details": None}}, status_code=403)
    return await call_next(request)


@app.middleware("http")
async def view_as_read_only(request: Request, call_next):
    """While a school admin views someone's screens (View as), nothing can be changed (app/auth/view_as.py)."""
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.url.path not in READ_ONLY_ALLOWED:
        from app.core.security import VIEW_COOKIE, read_token

        view = read_token(request.cookies.get(VIEW_COOKIE, ""))
        if view and view.get("kind") == "view":
            return JSONResponse({"error": {"code": "VIEW_ONLY", "message": "You are viewing someone's screens: nothing can be changed. Exit the view first.",
                                           "details": {"view_as": True}}}, status_code=403)
    return await call_next(request)


@app.get("/health/live", include_in_schema=False)
async def live() -> dict:
    return {"status": "ok", "version": VERSION}


@app.get("/health/ready", include_in_schema=False)
async def ready():
    problems = []
    try:
        async with SessionLocal() as s:
            await s.execute(text("select 1"))
    except Exception:  # noqa: BLE001
        problems.append("database")
    try:
        await ratelimit.client().ping()
    except Exception:  # noqa: BLE001
        problems.append("redis")
    if problems:
        return JSONResponse({"status": "not ready", "problems": problems, "version": VERSION}, status_code=503)
    return {"status": "ok", "version": VERSION}


app.include_router(auth_router)
app.include_router(audit_router)
app.include_router(setup_router)
app.include_router(school_info_router)
app.include_router(upload_router)
app.include_router(leaving_router)
app.include_router(students_router)
app.include_router(admissions_router)
app.include_router(home_router)
app.include_router(attendance_router)
app.include_router(exams_router)
app.include_router(challans_router)
app.include_router(view_as_router)
app.include_router(access_router)
app.include_router(choices_router)
app.include_router(timetable_router)
app.include_router(timetable_wizard_router)
app.include_router(staff_att_router)
app.include_router(staff_router)
app.include_router(payroll_router)
app.include_router(shortcuts_router)
app.include_router(subjects_router)
app.include_router(messages_router)
app.include_router(payments_router)
app.include_router(fees_router)
app.include_router(charges_router)
app.include_router(refunds_router)
app.include_router(console_internal)
app.include_router(licence_router)
app.include_router(pages_router)
app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")
