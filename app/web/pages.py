"""Server-rendered pages. Each page loads its own script; there are no inline scripts (the security policy forbids them)."""
from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.auth.models import Role, User
from app.core.config import settings
from app.core.deps import optional_user
from app.web.nav import menu_for

ROOT = Path(__file__).resolve().parents[2]
templates = Jinja2Templates(directory=str(ROOT / "templates"))
templates.env.globals.update(app_name=settings.app_name, school_name=settings.institute_name, demo_site=settings.demo_site)
router = APIRouter(include_in_schema=False)


def _page(request: Request, name: str, user: User | None, active: str = "", **extra):
    ctx = {"user": user, "active": active, "menu": menu_for(user.role_codes) if user else [],
           "role_labels": [Role.LABELS.get(r, r) for r in user.role_codes] if user else [], **extra}
    response = templates.TemplateResponse(request, name, ctx)
    response.headers["Cache-Control"] = "no-store"
    return response


def _to_login(request: Request) -> RedirectResponse:
    nxt = request.url.path if request.url.path not in ("/", "/login") else ""
    return RedirectResponse("/login" + (f"?next={nxt}" if nxt else ""), status_code=303)


@router.get("/")
async def root(user: User | None = Depends(optional_user)):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    return RedirectResponse(_first_step(user) or "/home", status_code=303)


def _first_step(user: User) -> str | None:
    """Where a person must go before anything else: their own password, then (school admins) two-step sign-in."""
    if user.must_change_password:
        return "/account/password"
    if user.needs_two_factor and not user.two_factor_on:
        return "/account/two-step"
    return None


@router.get("/login")
async def login_page(request: Request, user: User | None = Depends(optional_user)):
    if user is not None:
        return RedirectResponse("/", status_code=303)
    return _page(request, "login.html", None)


@router.get("/home")
async def home(request: Request, user: User | None = Depends(optional_user)):
    if user is None:
        return _to_login(request)
    if _first_step(user):
        return RedirectResponse(_first_step(user), status_code=303)
    return _page(request, "home.html", user, "home")


@router.get("/account/password")
async def password_page(request: Request, user: User | None = Depends(optional_user)):
    if user is None:
        return _to_login(request)
    return _page(request, "password.html", user, "password", first_time=user.must_change_password)


@router.get("/account/two-step")
async def two_step_page(request: Request, user: User | None = Depends(optional_user)):
    if user is None:
        return _to_login(request)
    if user.must_change_password:
        return RedirectResponse("/account/password", status_code=303)
    return _page(request, "two_step.html", user, "two-step", required=user.needs_two_factor)


@router.get("/admin/setup")
async def setup_page(request: Request, user: User | None = Depends(optional_user)):
    if user is None:
        return _to_login(request)
    if _first_step(user):
        return RedirectResponse(_first_step(user), status_code=303)
    if Role.ADMIN not in user.role_codes:
        return _page(request, "not_allowed.html", user)
    return _page(request, "setup.html", user, "setup")


@router.get("/admin/audit")
async def audit_page(request: Request, user: User | None = Depends(optional_user)):
    if user is None:
        return _to_login(request)
    if _first_step(user):
        return RedirectResponse(_first_step(user), status_code=303)
    if Role.ADMIN not in user.role_codes:
        return _page(request, "not_allowed.html", user)
    return _page(request, "audit.html", user, "audit")


STUDENT_STAFF = (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.ACCOUNTS)


async def _staff_page(request: Request, user: User | None, template: str, active: str, **extra):
    if user is None:
        return _to_login(request)
    if _first_step(user):
        return RedirectResponse(_first_step(user), status_code=303)
    if not set(user.role_codes) & set(STUDENT_STAFF):
        return _page(request, "not_allowed.html", user)
    return _page(request, template, user, active, **extra)


@router.get("/students")
async def students_page(request: Request, user: User | None = Depends(optional_user)):
    return await _staff_page(request, user, "students.html", "students")


@router.get("/students/upload")
async def upload_page(request: Request, user: User | None = Depends(optional_user)):
    return await _staff_page(request, user, "students_upload.html", "students")


@router.get("/students/new")
async def admit_page(request: Request, user: User | None = Depends(optional_user)):
    return await _staff_page(request, user, "student_form.html", "admit", student_id="")


@router.get("/students/{student_id}")
async def student_page(student_id: uuid.UUID, request: Request, user: User | None = Depends(optional_user)):
    return await _staff_page(request, user, "student_form.html", "students", student_id=str(student_id))


async def _roles_page(request: Request, user: User | None, roles: tuple[str, ...], template: str, active: str, **extra):
    if user is None:
        return _to_login(request)
    if _first_step(user):
        return RedirectResponse(_first_step(user), status_code=303)
    if not set(user.role_codes) & set(roles):
        return _page(request, "not_allowed.html", user)
    return _page(request, template, user, active, **extra)


@router.get("/admissions")
async def admissions_page(request: Request, user: User | None = Depends(optional_user)):
    return await _staff_page(request, user, "admissions.html", "admissions")


@router.get("/admissions/new")
async def applicant_new_page(request: Request, user: User | None = Depends(optional_user)):
    return await _staff_page(request, user, "applicant.html", "admissions", applicant_id="")


@router.get("/admissions/merit")
async def merit_page(request: Request, user: User | None = Depends(optional_user)):
    return await _staff_page(request, user, "merit.html", "admissions")


@router.get("/admissions/settings")
async def admission_settings_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, (Role.ADMIN,), "admission_settings.html", "admissions")


@router.get("/admissions/marking")
async def marking_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.TEACHER), "marking.html", "marking")


@router.get("/admissions/{applicant_id}/slip")
async def slip_page(applicant_id: uuid.UUID, request: Request, user: User | None = Depends(optional_user)):
    return await _staff_page(request, user, "slip.html", "admissions", applicant_id=str(applicant_id))


@router.get("/admissions/{applicant_id}")
async def applicant_page(applicant_id: uuid.UUID, request: Request, user: User | None = Depends(optional_user)):
    return await _staff_page(request, user, "applicant.html", "admissions", applicant_id=str(applicant_id))


@router.get("/certificates/{cert_id}")
async def certificate_page(cert_id: uuid.UUID, request: Request, user: User | None = Depends(optional_user)):
    return await _staff_page(request, user, "certificate.html", "students", cert_id=str(cert_id))


@router.get("/verify/{code}")
async def verify_page(code: str, request: Request):
    """Public: opened from a certificate's QR code."""
    return _page(request, "verify.html", None, code=code[:24])
