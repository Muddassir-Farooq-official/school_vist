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
from app.web.nav import groups, menu_for, portal_label

ROOT = Path(__file__).resolve().parents[2]
templates = Jinja2Templates(directory=str(ROOT / "templates"))
templates.env.globals.update(app_name=settings.app_name, school_name=settings.institute_name, demo_site=settings.demo_site)


def _version() -> str:
    import json

    try:
        return json.loads((ROOT / "app" / "releases.json").read_text(encoding="utf-8"))[0]["version"]
    except (OSError, ValueError, KeyError, IndexError):
        return "dev"


templates.env.globals.update(version=_version())
router = APIRouter(include_in_schema=False)


def _page(request: Request, name: str, user: User | None, active: str = "", **extra):
    from app.web.brand import _initials

    from app.web.office import OFFICES, office_of

    office = office_of(request, user)
    viewing_by = getattr(user, "viewing_by", None) if user else None
    shown_roles = [office] if office else (user.base_role_codes if user else [])
    menu = menu_for(user.base_role_codes if user and not office else shown_roles, None if office else getattr(user, "areas", None)) if user else []
    brand = getattr(request.state, "brand", None) or {"name": settings.institute_name, "short_name": settings.institute_name, "initials": "S",
                                                      "has_logo": False, "logo_url": "", "is_demo": settings.demo_site, "theme_color": "#0b1f4d"}
    have = {m["slug"] for m in menu}
    ctx = {"user": user, "active": active, "menu": menu, "menu_groups": groups(menu), "brand": brand,
           "shortcuts": [x for x in (user.shortcuts or []) if x in have] if user else [],
           "portal_label": (OFFICES[office] if office else portal_label(user.role_codes)) if user else "",
           "user_initials": _initials(user.full_name) if user else "",
           "role_labels": [Role.LABELS.get(r, r) for r in shown_roles] if user else [],
           "shown_roles": shown_roles, "office": OFFICES.get(office or "", ""), "viewing_by": viewing_by.full_name if viewing_by else "", **extra}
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
    if getattr(user, "viewing_by", None) is not None:
        return None                                         # viewing someone: their first-time steps are theirs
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


@router.get("/office/{code}")
async def open_office(code: str, request: Request, user: User | None = Depends(optional_user)):
    """A school admin opens the Principal's or Accounts office (its menu and home); /office/leave goes back."""
    from app.web.office import OFFICE_COOKIE, OFFICES

    if user is None:
        return _to_login(request)
    r = RedirectResponse("/home", status_code=303)
    if code == "leave" or Role.ADMIN not in user.role_codes or code.upper() not in OFFICES:
        r.delete_cookie(OFFICE_COOKIE, path="/")
        return r
    r.set_cookie(OFFICE_COOKIE, code.upper(), max_age=12 * 3600, httponly=True, secure=settings.cookie_secure, samesite="strict", path="/")
    return r


@router.get("/admin/access")
async def access_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, (Role.ADMIN,), "access.html", "access")


@router.get("/admin/view-as")
async def view_as_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, (Role.ADMIN,), "view_as.html", "view-as")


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


@router.get("/admin/lists")
async def lists_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, (Role.ADMIN, Role.PRINCIPAL), "choices.html", "choices")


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


STUDENT_STAFF = (Role.ADMIN, Role.PRINCIPAL, Role.ACCOUNTS)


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
    return await _staff_page(request, user, "students_upload.html", "upload")


@router.get("/students/new")
async def admit_page(request: Request, user: User | None = Depends(optional_user)):
    return await _staff_page(request, user, "student_form.html", "admit", student_id="", embed=request.query_params.get("embed") == "1")


@router.get("/students/{student_id}")
async def student_page(student_id: uuid.UUID, request: Request, user: User | None = Depends(optional_user)):
    return await _staff_page(request, user, "student_form.html", "students", student_id=str(student_id), embed=request.query_params.get("embed") == "1")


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
    return await _staff_page(request, user, "merit.html", "merit")


@router.get("/admissions/settings")
async def admission_settings_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, (Role.ADMIN,), "admission_settings.html", "admission-settings")


@router.get("/fees/challans")
async def challans_page(request: Request, user: User | None = Depends(optional_user)):
    return await _staff_page(request, user, "challans.html", "challans")


@router.get("/fees/challans/print")
async def challans_print_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, (Role.ADMIN, Role.ACCOUNTS, Role.PARENT, Role.STUDENT), "challan_print.html", "challans")


ATT = (Role.ADMIN, Role.PRINCIPAL, Role.TEACHER)


@router.get("/sw.js", include_in_schema=False)
async def service_worker():
    from pathlib import Path

    from fastapi.responses import Response
    body = (Path(__file__).resolve().parents[2] / "static" / "js" / "sw.js").read_bytes()
    return Response(body, media_type="application/javascript", headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"})


@router.get("/messages")
async def messages_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, Role.ALL, "messages.html", "messages")


@router.get("/attendance")
async def attendance_page(request: Request, user: User | None = Depends(optional_user)):
    """The Attendance hub (as in vist_lms): Needs attention, Mark attendance, Correction requests, Teachers, Registers,
    Lock the month, Holidays & class teachers."""
    return await _roles_page(request, user, ATT, "attendance.html", "roll-call")


@router.get("/attendance/register")
async def register_page(request: Request):
    q = f"?{request.url.query}" if request.url.query else ""
    return RedirectResponse(f"/attendance{q}#registers", status_code=302)


@router.get("/attendance/setup")
async def attendance_setup_page():
    return RedirectResponse("/attendance#holidays", status_code=302)


EX_OFFICE = (Role.ADMIN, Role.PRINCIPAL)


@router.get("/exams")
async def exams_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, EX_OFFICE, "exams.html", "exams", exam_id="")


@router.get("/exams/marks")
async def exam_marks_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, ATT, "exam_marks.html", "exam-marks")


@router.get("/exams/{exam_id}")
async def exam_page(exam_id: uuid.UUID, request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, EX_OFFICE, "exams.html", "exams", exam_id=str(exam_id))


@router.get("/exams/{exam_id}/results")
async def exam_results_page(exam_id: uuid.UUID, request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, ATT, "exam_results.html", "exams", exam_id=str(exam_id))


@router.get("/report-card/{exam_id}")
async def report_cards_page(exam_id: uuid.UUID, request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, ATT, "report_card.html", "exams", exam_id=str(exam_id), student_id="")


@router.get("/report-card/{exam_id}/{student_id}")
async def report_card_page(exam_id: uuid.UUID, student_id: uuid.UUID, request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, Role.ALL, "report_card.html", "home", exam_id=str(exam_id), student_id=str(student_id))


@router.get("/subjects")
async def subjects_page(request: Request, user: User | None = Depends(optional_user)):
    """The Subjects page (as vist_lms's Courses): Catalog, Curriculum, Offerings, Teacher performance."""
    return await _roles_page(request, user, (Role.ADMIN, Role.PRINCIPAL), "subjects.html", "subjects")


@router.get("/teaching")
async def teaching_page():
    return RedirectResponse("/subjects#offerings", status_code=302)


@router.get("/timetable")
async def timetable_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, Role.ALL, "timetable.html", "timetable")


@router.get("/diary")
async def diary_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, Role.ALL, "diary.html", "diary")


STAFF_OFFICE = (Role.ADMIN, Role.PRINCIPAL, Role.ACCOUNTS)


@router.get("/staff")
async def staff_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, STAFF_OFFICE, "staff.html", "staff")


@router.get("/staff/new")
async def staff_new_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, (Role.ADMIN,), "staff_form.html", "staff", staff_id=None, embed=request.query_params.get("embed") == "1")


@router.get("/staff/attendance")
async def staff_attendance_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, STAFF_OFFICE, "staff_attendance.html", "staff-attendance")


@router.get("/staff/register")
async def staff_register_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, STAFF_OFFICE, "staff_register.html", "staff-register")


@router.get("/payroll")
async def payroll_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, (Role.ADMIN, Role.ACCOUNTS), "payroll.html", "payroll", run_id=None)


@router.get("/payroll/salaries")
async def salaries_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, (Role.ADMIN, Role.ACCOUNTS), "salaries.html", "salaries")


@router.get("/payroll/advances")
async def advances_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, (Role.ADMIN, Role.ACCOUNTS), "advances.html", "advances")


@router.get("/payroll/{run_id}")
async def payroll_run_page(run_id: uuid.UUID, request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, (Role.ADMIN, Role.ACCOUNTS), "payroll.html", "payroll", run_id=str(run_id))


@router.get("/pay-slips/{run_id}")
async def pay_slips_page(run_id: uuid.UUID, request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, (Role.ADMIN, Role.ACCOUNTS), "pay_slip.html", "payroll", run_id=str(run_id), slip_id=None)


@router.get("/pay-slip/{slip_id}")
async def pay_slip_page(slip_id: uuid.UUID, request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, Role.ALL, "pay_slip.html", "my-pay", slip_id=str(slip_id), run_id=None)


@router.get("/my-pay")
async def my_pay_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, (Role.ADMIN, Role.PRINCIPAL, Role.ACCOUNTS, Role.TEACHER), "my_pay.html", "my-pay")


@router.get("/staff/{staff_id}")
async def staff_one_page(staff_id: uuid.UUID, request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, STAFF_OFFICE, "staff_form.html", "staff", staff_id=str(staff_id), embed=request.query_params.get("embed") == "1")


@router.get("/fees/pay")
async def pay_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, (Role.ADMIN, Role.ACCOUNTS), "pay.html", "pay")


@router.get("/fees/payments")
async def payments_page(request: Request, user: User | None = Depends(optional_user)):
    return await _staff_page(request, user, "payments.html", "received")


@router.get("/fees/defaulters")
async def defaulters_page(request: Request, user: User | None = Depends(optional_user)):
    return await _staff_page(request, user, "defaulters.html", "defaulters")


@router.get("/fees/receipts/{payment_id}")
async def receipt_page(payment_id: uuid.UUID, request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, Role.ALL, "receipt.html", "received", payment_id=str(payment_id))


@router.get("/fees")
async def fees_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, (Role.ADMIN, Role.ACCOUNTS, Role.PRINCIPAL), "fees.html", "fees")


@router.get("/fees/approvals")
async def approvals_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, (Role.ADMIN,), "approvals.html", "approvals")


@router.get("/fees/setup")
async def fee_setup_page():
    """Fee setup became the Fees page's tabs (11.4): old links and bookmarks land on its amounts."""
    return RedirectResponse("/fees#amounts", status_code=302)


@router.get("/admissions/marking")
async def marking_page(request: Request, user: User | None = Depends(optional_user)):
    return await _roles_page(request, user, (Role.ADMIN, Role.PRINCIPAL, Role.TEACHER), "marking.html", "marking")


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


def error_page(request: Request, status: int, title: str, text: str):
    """A wrong address or a fault, as a page in the school's look (not raw JSON)."""
    response = _page(request, "error.html", None, status_code=status, title=title, text=text)
    response.status_code = status
    return response


# ------------------------------------------------------------------ installable as an app (owner's decision: a web app installed from the browser)
@router.get("/manifest.webmanifest")
async def manifest(request: Request):
    from fastapi.responses import JSONResponse as _J

    b = getattr(request.state, "brand", None) or {}
    name = b.get("name") or settings.institute_name
    return _J({"name": name, "short_name": (b.get("short_name") or name)[:12], "start_url": "/", "scope": "/", "display": "standalone",
               "background_color": "#f4f7fb", "theme_color": "#0b1f4d",
               "icons": [{"src": "/app-icon-192.png", "sizes": "192x192", "type": "image/png"},
                         {"src": "/app-icon-512.png", "sizes": "512x512", "type": "image/png"},
                         {"src": "/app-icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}]},
              media_type="application/manifest+json", headers={"Cache-Control": "no-cache"})


@router.get("/app-icon-{size}.png")
async def app_icon(size: int, request: Request):
    """The school's logo on a white square (or its initials on navy), at the size a phone asks for."""
    import io

    from fastapi.responses import Response
    from PIL import Image, ImageDraw, ImageFont

    if size not in (180, 192, 512):
        from fastapi import HTTPException

        raise HTTPException(404)
    b = getattr(request.state, "brand", None) or {}
    from app.students.leaving import _logo_dir
    from app.web.brand import current

    b = b or await current()
    logo = None
    if b.get("has_logo"):
        name = b["logo_url"].split("v=", 1)[-1]
        p = _logo_dir() / name
        if p.is_file():
            logo = Image.open(p).convert("RGBA")
    if logo is not None:
        img = Image.new("RGBA", (size, size), (255, 255, 255, 255))
        logo.thumbnail((int(size * 0.78), int(size * 0.78)))
        img.alpha_composite(logo, ((size - logo.width) // 2, (size - logo.height) // 2))
    else:
        img = Image.new("RGBA", (size, size), (11, 31, 77, 255))
        d = ImageDraw.Draw(img)
        font: ImageFont.FreeTypeFont | ImageFont.ImageFont
        try:
            font = ImageFont.truetype("DejaVuSans-Bold.ttf", int(size * 0.38))
        except OSError:
            font = ImageFont.load_default(size=int(size * 0.38))   # Pillow 10.1+: a real-size font when DejaVu is not installed
        t = b.get("initials") or "S"
        box = d.textbbox((0, 0), t, font=font)
        d.text(((size - (box[2] - box[0])) / 2 - box[0], (size - (box[3] - box[1])) / 2 - box[1]), t, fill=(245, 180, 0, 255), font=font)
    out = io.BytesIO()
    img.convert("RGB").save(out, "PNG")
    return Response(out.getvalue(), media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})
