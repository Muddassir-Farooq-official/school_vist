"""The credit-hour limit on enrolment, with an administrator override."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.core.config import settings
from tests.integration.test_attendance_and_grading import TERM_END, TERM_START, _login, _setup_offering_with_enrolled_students

pytestmark = pytest.mark.asyncio
A = "/api/v1/academics"


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_login_per_minute", 1000)
    monkeypatch.setattr(settings, "rate_limit_login_per_username_per_hour", 1000)


async def _program_of(client, code):
    return next(p["id"] for p in (await client.get("/api/v1/programs")).json() if p["code"] == code)


async def _course_offering(client, program_id, code, credit_hours=3):
    c = await client.post(f"{A}/courses", json={"code": code, "title": f"Course {code}", "credit_hours": credit_hours})
    assert c.status_code == 201, c.text
    cid = c.json()["id"]
    assert (await client.post(f"{A}/courses/{cid}/programs", json={"program_id": program_id, "semester_number": 1})).status_code in (200, 201)
    o = await client.post(f"{A}/offerings", json={"course_id": cid, "term_label": "Fall 2026", "term_start_date": str(TERM_START), "term_end_date": str(TERM_END)})
    assert o.status_code == 201, o.text
    await client.patch(f"{A}/offerings/{o.json()['id']}", json={"is_open_for_enrollment": True})
    return cid, o.json()["id"]


async def test_an_overload_above_the_credit_limit_needs_an_administrator_and_a_reason(app_client, admin_user, db_session):
    off1, [(sid, _u, _e)] = await _setup_offering_with_enrolled_students(app_client, code="OVL", n_students=1, cnic_base=7200)
    pid = await _program_of(app_client, "OVL")
    _c, big = await _course_offering(app_client, pid, "OVL-BIG", credit_hours=10)
    _c, big2 = await _course_offering(app_client, pid, "OVL-BIG2", credit_hours=10)
    assert (await app_client.post(f"{A}/offerings/{big}/enroll-student", json={"student_id": sid})).status_code == 201   # 3 + 10 = 13
    batch = await app_client.post(f"{A}/offerings/{big2}/enroll-batch", json={"student_ids": [sid]})
    assert batch.status_code == 200
    (f,) = batch.json()["failed"]
    assert f["overridable"] == "CREDIT_LIMIT" and f["student_id"] == sid and "limit" in f["reason"]          # 23 > 18
    ok = await app_client.post(f"{A}/offerings/{big2}/enroll-student", json={"student_id": sid, "override_reason": "Final semester, approved by HOD"})
    assert ok.status_code == 201, ok.text
