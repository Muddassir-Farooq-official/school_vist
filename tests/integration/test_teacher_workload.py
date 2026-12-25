"""Teacher workload (app/timetabling/workload.py): credit hours a week while terms run, the institute's 12-18 range
(or a teacher's own), refusing a section above the most unless a reason is given, a combined class counting once,
suggestions and proposals for the least busy teachers, and what is free when."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.audit.models import AuditLog
from app.core.clock import institute_today
from app.core.config import settings
from app.employees.models import Employee
from tests.integration.test_announcements import _staff
from tests.integration.test_attendance_and_grading import _get_or_create_period, _login_admin

pytestmark = pytest.mark.asyncio
A = "/api/v1/academics"
S = "/api/v1/academics/timetable/smart"
TERM, LATER = "Load Fall", "Load Spring"
TODAY = institute_today()
START, END = TODAY - timedelta(days=10), TODAY + timedelta(days=80)


@pytest.fixture(autouse=True)
def _q(monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_login_per_minute", 1000)
    monkeypatch.setattr(settings, "rate_limit_login_per_username_per_hour", 1000)
    monkeypatch.setattr(settings, "teacher_load_min_credit_hours", 12)
    monkeypatch.setattr(settings, "teacher_load_max_credit_hours", 18)


async def _setup(client, db, n_courses=8):
    await _login_admin(client)
    prog = (await client.post("/api/v1/programs", json={"code": "LDP", "name": "BS Load", "duration_years": 4, "total_semesters": 8})).json()["id"]
    courses = []
    for i in range(n_courses):
        cid = (await client.post(f"{A}/courses", json={"code": f"LD{i:02d}", "title": f"Load {i}", "credit_hours": 3})).json()["id"]
        assert (await client.post(f"{A}/courses/{cid}/programs", json={"program_id": prog, "semester_number": 1 + i % 2})).status_code in (200, 201)
        courses.append(cid)
    t = {}
    for i, code in enumerate(("LTA", "LTB", "LTC")):
        await _staff(client, db, code, "TEACHER", f"35202-77{i}0001-1")
        t[code] = str((await db.execute(select(Employee).where(Employee.first_name == code))).scalar_one().id)
    return courses, t


async def _offer(client, course, sec="A", term=TERM, start=START, end=END, teacher=None, reason=None):
    body = {"course_id": course, "term_label": term, "section_label": sec, "term_start_date": str(start), "term_end_date": str(end)}
    if teacher:
        body["assigned_teacher_id"] = teacher
    if reason:
        body["load_override_reason"] = reason
    return await client.post(f"{A}/offerings", json=body)


async def test_what_is_free(app_client, admin_user, db_session):
    courses, t = await _setup(app_client, db_session)
    p1 = await _get_or_create_period(app_client, "08:00:00", "08:50:00")
    await _get_or_create_period(app_client, "09:00:00", "09:50:00")
    for name in ("FR1", "FR2"):
        assert (await app_client.post(f"{A}/rooms", json={"name": name, "kind": "CLASS", "seats": 40})).status_code in (200, 201)
    o = (await _offer(app_client, courses[0], teacher=t["LTA"])).json()["id"]
    assert (await app_client.post(f"{A}/offerings/{o}/timetable-slots", json={"day_of_week": "MONDAY", "period_id": p1, "room": "FR1"})).status_code == 201
    assert (await app_client.put(f"{S}/teachers/{t['LTC']}/availability", json={"blocked": [f"MONDAY|{p1}"]})).status_code == 200
    f = await app_client.get(f"{S}/free", params={"terms": TERM})
    assert f.status_code == 200, f.text
    f = f.json()
    cell = f["cells"][f"MONDAY|{p1}"]
    assert [r["name"] for r in cell["free_rooms"]] == ["FR2"]
    free_t = {x["id"] for x in cell["free_teachers"]}
    assert t["LTA"] not in free_t and t["LTC"] not in free_t and t["LTB"] in free_t       # busy / unavailable / free
    assert cell["classes"] == ["LD00 A · FR1"]
    tue = f["cells"][f"TUESDAY|{p1}"]
    assert len(tue["free_rooms"]) == 2 and t["LTA"] in {x["id"] for x in tue["free_teachers"]}
    cls = next(c for c in f["classes"] if "Sem 1" in c)
    assert f["class_busy"][cls] == [f"MONDAY|{p1}"]


async def test_the_range_is_a_setting(app_client, admin_user, db_session):
    await _login_admin(app_client)
    r = await app_client.put("/api/v1/policy", json={"values": {"teacher_load_min_credit_hours": 20, "teacher_load_max_credit_hours": 18}})
    assert r.status_code == 422 and "cannot be more than" in r.text
    ok = await app_client.put("/api/v1/policy", json={"values": {"teacher_load_min_credit_hours": 10, "teacher_load_max_credit_hours": 16}})
    assert ok.status_code == 200
    assert (settings.teacher_load_min_credit_hours, settings.teacher_load_max_credit_hours) == (10, 16)
