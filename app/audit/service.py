"""Writing to the audit log. A failed sign-in is written in its own transaction, because the request that caused it is
rolled back."""
from __future__ import annotations

import re

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.core.db import SessionLocal

LABELS = {
    "auth.sign_in": "Signed in", "auth.sign_in_failed": "Sign-in failed", "auth.sign_out": "Signed out",
    "auth.password_changed": "Changed their password", "auth.two_factor_on": "Turned on two-step sign-in",
    "auth.two_factor_failed": "Wrong two-step code", "auth.two_factor_reset": "Two-step sign-in reset",
    "auth.admin_created": "Administrator created", "auth.password_reset": "Password reset",
    "setup.school": "School details", "setup.session": "Sessions", "setup.class": "Classes",
    "setup.group": "Groups", "setup.subject": "Subjects", "setup.sections": "Sections", "console.licence": "Licence", "console.job": "Backup request",
    "students.admit": "Admission", "students.change": "Student record", "students.sign_in": "Sign-in given", "students.renumber": "Roll numbers", "students.upload": "Students uploaded", "students.leave": "Left / struck off", "students.readmit": "Admitted again",
    "certificates.issue": "Certificate given", "certificates.print": "Certificate printed", "setup.logo": "School logo",
    "admissions.inquiry": "Inquiry", "admissions.change": "Application", "admissions.form": "Form complete", "admissions.marks": "Test marks",
    "admissions.admit": "Admitted from application", "admissions.close": "Application closed", "admissions.reopen": "Application reopened",
    "admissions.settings": "Admission settings", "admissions.seats": "Class 11 seats",
    "fees.rules": "Fee rules", "fees.head": "Kinds of fee", "fees.amounts": "Fee amounts", "fees.student": "Student fee terms",
    "fees.challans": "Challans made", "fees.challan_cancel": "Challan cancelled",
    "fees.payment": "Fee received", "fees.payment_cancel": "Payment cancelled",
    "attendance.roll_call": "Roll call", "attendance.class_teacher": "Class teacher", "attendance.holiday": "Holiday",
    "messages.notice": "Notice sent", "messages.fee_reminders": "Fee reminders",
    "exams.exam": "Exam", "timetable.periods": "Periods", "timetable.slot": "Timetable", "diary.write": "Diary", "subjects.catalog": "Subject catalog", "attendance.correction": "Attendance correction", "attendance.lock": "Attendance lock", "staff.add": "Staff added", "staff.change": "Staff record", "staff.password": "Staff password", "staff.left": "Staff left", "staff.back": "Staff back", "staff.attendance": "Staff attendance", "payroll.salary": "Salary", "payroll.advance": "Advance", "payroll.run": "Pay sheet", "payroll.slip": "Pay slip", "payroll.final": "Pay sheet final", "payroll.reopen": "Pay sheet opened again", "payroll.paid": "Salary paid", "exams.marks": "Exam marks", "exams.teaching": "Subject teacher", "exams.scale": "Grade scale",
}


def device_of(ua: str) -> str:
    """'Chrome on Android', 'Safari on iPhone', ... from a user agent; good enough for a person to recognise."""
    ua = ua or ""
    system = next((name for pat, name in ((r"iPhone", "iPhone"), (r"iPad", "iPad"), (r"Android", "Android"), (r"Windows", "Windows"),
                                           (r"Mac OS X|Macintosh", "Mac"), (r"Linux", "Linux")) if re.search(pat, ua)), "")
    browser = next((name for pat, name in ((r"Edg/", "Edge"), (r"OPR/|Opera", "Opera"), (r"SamsungBrowser", "Samsung Internet"),
                                            (r"Chrome/", "Chrome"), (r"Firefox/", "Firefox"), (r"Safari/", "Safari")) if re.search(pat, ua)), "")
    if not (system or browser):
        return ua[:80]
    return f"{browser or 'Browser'} on {system}" if system else browser


def _from(request: Request | None) -> tuple[str, str]:
    if request is None:
        return "", ""
    ip = request.headers.get("x-real-ip") or (request.client.host if request.client else "")
    return ip[:64], device_of(request.headers.get("user-agent", ""))[:160]


def _event(action: str, *, actor=None, actor_name: str = "", entity_type: str = "", entity_id: str = "", summary: str = "",
           details: dict | None = None, request: Request | None = None) -> AuditEvent:
    ip, device = _from(request)
    return AuditEvent(action=action, actor_user_id=getattr(actor, "id", None),
                      actor_name=(actor_name or getattr(actor, "full_name", "") or "")[:160], entity_type=entity_type,
                      entity_id=str(entity_id or "")[:64], summary=(summary or LABELS.get(action, action))[:300], ip=ip, device=device,
                      details=details or {})


async def record(db: AsyncSession, action: str, **kw) -> None:
    """In the request's own transaction: kept only if the request succeeds."""
    db.add(_event(action, **kw))


async def record_now(action: str, **kw) -> None:
    """In a transaction of its own: kept even when the request fails (a failed sign-in)."""
    async with SessionLocal() as s:
        s.add(_event(action, **kw))
        await s.commit()
