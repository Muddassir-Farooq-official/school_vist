"""The areas of the portal that Access control hands out (11.8), each at View or Change, as the owner chose (December 2026).

An area is a part of the portal: its pages and its API. Someone given an area is, on those pages only, treated as the
built-in role that does that work (`acts_as`). View lets them open and read; Change lets them do everything there.
Access control itself, View as and Other offices are never handed out: they stay with the School admin role.
"""
from __future__ import annotations

from app.auth.models import Role

AREAS: dict[str, dict] = {
    "admissions": {"label": "Admissions", "hint": "Inquiries, admission tests, merit list", "acts_as": Role.ADMIN,
                   "paths": ["/admissions", "/api/v1/admissions"]},
    "students": {"label": "Students", "hint": "Student records, admitting, families, leaving and certificates, Excel upload", "acts_as": Role.ADMIN,
                 "paths": ["/students", "/api/v1/students", "/certificates"]},
    "attendance": {"label": "Student attendance", "hint": "Roll calls, registers, corrections, holidays", "acts_as": Role.ADMIN,
                   "paths": ["/attendance", "/api/v1/attendance"]},
    "exams": {"label": "Exams and results", "hint": "Exams, marks, results, report cards", "acts_as": Role.ADMIN,
              "paths": ["/exams", "/api/v1/exams", "/report-card"]},
    "teaching": {"label": "Subjects and timetable", "hint": "Subjects, subject teachers, the timetable maker", "acts_as": Role.ADMIN,
                 "paths": ["/subjects", "/api/v1/subjects", "/api/v1/teaching", "/timetable", "/api/v1/timetable"]},
    "fees": {"label": "Fee collection", "hint": "Taking payments, challans, fees received, defaulters, student fee accounts", "acts_as": Role.ACCOUNTS,
             "paths": ["/fees", "/api/v1/fees"]},
    "fee_setup": {"label": "Fee setup", "hint": "Kinds of fee, amounts by class, due date, fine and bank", "acts_as": Role.ADMIN,
                  "paths": ["/api/v1/fees/setup", "/api/v1/fees/rules", "/api/v1/fees/heads", "/api/v1/fees/amounts", "/api/v1/fees/charge-items"]},
    "staff": {"label": "Employees and staff attendance", "hint": "Employee records, sign-ins, staff attendance and register", "acts_as": Role.ADMIN,
              "paths": ["/staff", "/api/v1/staff", "/api/v1/staff-attendance"]},
    "payroll": {"label": "Payroll", "hint": "Salaries, advances, pay sheets", "acts_as": Role.ACCOUNTS,
                "paths": ["/payroll", "/api/v1/payroll"]},
    "messages": {"label": "Notices and messages", "hint": "Sending notices to classes, staff and families", "acts_as": Role.ADMIN,
                 "paths": ["/api/v1/messages"]},
    "setup": {"label": "School setup and lists", "hint": "Sessions, classes, sections, admission settings, dropdown lists", "acts_as": Role.ADMIN,
              "paths": ["/admin/setup", "/api/v1/setup", "/admissions/settings", "/api/v1/admissions/settings", "/admin/lists", "/api/v1/choices"]},
    "audit": {"label": "Audit log", "hint": "Who changed what (view only)", "acts_as": Role.ADMIN, "view_only": True,
              "paths": ["/admin/audit", "/api/v1/audit"]},
}

LEVELS = ("view", "change")
SAFE = ("GET", "HEAD", "OPTIONS")

# ready-made roles to start from (Access control → Roles → New role)
TEMPLATES: list[dict] = [
    {"name": "Fee clerk", "description": "Takes payments and prints challans", "areas": {"fees": "change", "students": "view"}},
    {"name": "Admission desk", "description": "Inquiries, tests and admitting students", "areas": {"admissions": "change", "students": "change"}},
    {"name": "Receptionist", "description": "Inquiries at the front desk; looks up students", "areas": {"admissions": "change", "students": "view"}},
    {"name": "Exam coordinator", "description": "Exams, marks and results", "areas": {"exams": "change", "teaching": "view", "students": "view"}},
    {"name": "Timetable in-charge", "description": "Subjects, subject teachers and the timetable", "areas": {"teaching": "change"}},
    {"name": "Attendance officer", "description": "Students' and staff attendance", "areas": {"attendance": "change", "staff": "view", "students": "view"}},
    {"name": "HR officer", "description": "Employees, staff attendance and payroll", "areas": {"staff": "change", "payroll": "change"}},
]


def areas_of(path: str) -> list[str]:
    """The areas a page or API path is in, the closest first (Fee setup, then Fees, for /api/v1/fees/rules)."""
    hits: dict[str, int] = {}
    for key, a in AREAS.items():
        for p in a["paths"]:
            if path == p or path.startswith(p + "/"):
                hits[key] = max(hits.get(key, 0), len(p))
    return sorted(hits, key=lambda k: -hits[k])


def area_of(path: str) -> str | None:
    found = areas_of(path)
    return found[0] if found else None


def clean_levels(areas: dict) -> dict:
    out = {}
    for k, v in (areas or {}).items():
        if k in AREAS and v in LEVELS:
            out[k] = "view" if AREAS[k].get("view_only") else v
    return out
