"""Letter grades: the arithmetic, the grading scale, and grades frozen at publication (corrected only by a correction)."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, select

from app.academics.grade_scale import STANDARD_SCALE, GradeScaleService, gpa, grade_for
from app.academics.models import Enrollment, EnrollmentOutcome, EnrollmentResult, EnrollmentStatus, ResultSheet, ResultSheetStatus
from app.core.config import settings
from app.notifications.models import Notification
from tests.integration.test_attendance_and_grading import _login, _login_admin, _setup_offering_with_enrolled_students
from tests.integration.test_result_sheets import _class, _fill, _mark, _as_teacher

pytestmark = pytest.mark.asyncio
R = "/api/v1/results"
A = "/api/v1/academics"
SP = "StudentPass123!"


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_login_per_minute", 1000)
    monkeypatch.setattr(settings, "rate_limit_login_per_username_per_hour", 1000)


async def _result(db_session, enrollment_id) -> EnrollmentResult:
    db_session.expire_all()
    return (await db_session.execute(select(EnrollmentResult).where(EnrollmentResult.enrollment_id == uuid.UUID(str(enrollment_id))))).scalar_one()


def standard():
    return [SimpleNamespace(letter=l, min_percent=m, grade_points=p, is_passing=ok) for l, m, p, ok in STANDARD_SCALE]


# ====================================================================== the arithmetic
def test_each_percentage_earns_the_right_letter_at_the_edges():
    s = standard()
    expect = [(100, "A", 4.0), (85, "A", 4.0), (84.99, "A-", 3.66), (80, "A-", 3.66), (79.99, "B+", 3.33), (75, "B+", 3.33), (74.99, "B", 3.0), (71, "B", 3.0), (70.99, "B-", 2.66),
              (68, "B-", 2.66), (64, "C+", 2.33), (61, "C", 2.0), (58, "C-", 1.66), (54, "D+", 1.33), (50, "D", 1.0)]
    for pct, letter, points in expect:
        assert grade_for(s, pct, True) == (letter, points), pct
    assert grade_for(s, 49.99, True) == ("D", 1.0)            # passed on a lower pass mark: never below the lowest passing grade
    assert grade_for(s, 30, False) == ("F", 0.0)
    assert grade_for(s, 95, False) == ("F", 0.0)              # failed for attendance: F whatever the marks


def test_gpa_is_weighted_by_credit_hours_and_rounds_half_up():
    assert gpa([(4.0, 3), (3.0, 3)]) == 3.5
    assert gpa([(4.0, 3), (2.0, 1)]) == 3.5                    # (12 + 2) / 4
    assert gpa([(4.0, 1), (2.0, 3)]) == 2.5                    # a 3-credit course counts three times a 1-credit one
    assert gpa([(3.66, 3), (2.33, 3)]) == 3.0                  # 2.995 rounds UP to 3.00
    assert gpa([(0.0, 3)]) == 0.0
    assert gpa([]) is None and gpa([(4.0, 0)]) is None


def test_a_proposed_scale_is_checked_in_plain_language():
    ok = [{"letter": l, "min_percent": m, "grade_points": p, "is_passing": ok} for l, m, p, ok in STANDARD_SCALE]
    assert GradeScaleService.validate(ok) == []
    simple = [{"letter": "A", "min_percent": 80, "grade_points": 4, "is_passing": True}, {"letter": "B", "min_percent": 60, "grade_points": 3, "is_passing": True},
              {"letter": "F", "min_percent": 0, "grade_points": 0, "is_passing": False}]
    assert GradeScaleService.validate(simple) == []
    bad = lambda items: " ".join(GradeScaleService.validate(items))                                              # noqa: E731
    assert "start at 0%" in bad([{"letter": "A", "min_percent": 80, "grade_points": 4, "is_passing": True}, {"letter": "F", "min_percent": 10, "grade_points": 0, "is_passing": False}])
    assert "same name" in bad([{"letter": "A", "min_percent": 80, "grade_points": 4, "is_passing": True}, {"letter": "a", "min_percent": 40, "grade_points": 2, "is_passing": True}, {"letter": "F", "min_percent": 0, "grade_points": 0, "is_passing": False}])
    assert "same percentage" in bad([{"letter": "A", "min_percent": 50, "grade_points": 4, "is_passing": True}, {"letter": "B", "min_percent": 50, "grade_points": 3, "is_passing": True}, {"letter": "F", "min_percent": 0, "grade_points": 0, "is_passing": False}])
    assert "never earn fewer" in bad([{"letter": "A", "min_percent": 80, "grade_points": 2, "is_passing": True}, {"letter": "B", "min_percent": 60, "grade_points": 3, "is_passing": True}, {"letter": "F", "min_percent": 0, "grade_points": 0, "is_passing": False}])
    assert "at least one grade as passing" in bad([{"letter": "A", "min_percent": 80, "grade_points": 4, "is_passing": True}, {"letter": "B", "min_percent": 0, "grade_points": 3, "is_passing": True}])
    assert "cannot sit above" in bad([{"letter": "A", "min_percent": 80, "grade_points": 4, "is_passing": False}, {"letter": "B", "min_percent": 40, "grade_points": 3, "is_passing": True}, {"letter": "F", "min_percent": 0, "grade_points": 0, "is_passing": False}])
    assert "between 2 and 20" in bad([{"letter": "A", "min_percent": 0, "grade_points": 4, "is_passing": True}])


# ====================================================================== the scale, through the API
async def test_the_scale_starts_standard_and_only_the_administration_changes_it(app_client, admin_user, db_session):
    await _login_admin(app_client)
    entries = (await app_client.get(f"{R}/scale")).json()
    assert [(e["letter"], e["min_percent"], e["grade_points"]) for e in entries[:3]] == [("A", 85.0, 4.0), ("A-", 80.0, 3.66), ("B+", 75.0, 3.33)] and len(entries) == 11 and entries[-1]["is_passing"] is False
    bad = await app_client.put(f"{R}/scale", json={"entries": [{"letter": "A", "min_percent": 80, "grade_points": 4, "is_passing": True}, {"letter": "F", "min_percent": 20, "grade_points": 0, "is_passing": False}]})
    assert bad.status_code == 422 and "start at 0%" in bad.text
    new = {"entries": [{"letter": "A", "min_percent": 80, "grade_points": 4, "is_passing": True}, {"letter": "B", "min_percent": 65, "grade_points": 3, "is_passing": True},
                       {"letter": "C", "min_percent": 50, "grade_points": 2, "is_passing": True}, {"letter": "F", "min_percent": 0, "grade_points": 0, "is_passing": False}]}
    ok = (await app_client.put(f"{R}/scale", json=new)).json()
    assert [e["letter"] for e in ok["entries"]] == ["A", "B", "C", "F"] and ok["warning"] is None
    odd = {"entries": [{"letter": "P", "min_percent": 40, "grade_points": 2, "is_passing": True}, {"letter": "F", "min_percent": 0, "grade_points": 0, "is_passing": False}]}
    assert "pass mark" in (await app_client.put(f"{R}/scale", json=odd)).json()["warning"]              # warned, not blocked
    log = (await db_session.execute(select(__import__("app.audit.models", fromlist=["AuditLog"]).AuditLog).where(__import__("app.audit.models", fromlist=["AuditLog"]).AuditLog.action == "grade_scale.replaced"))).scalars().all()
    assert len(log) >= 2                                                                              # every change is on record
    from tests.integration.test_announcements import _first_login, _staff
    from tests.integration.test_teacher_content_and_bulk_timetable import _teacher_session
    offering_id, students = await _setup_offering_with_enrolled_students(app_client, code="GS1", n_students=1)
    _tid, teacher = await _teacher_session(app_client, db_session, "TGS1", "35202-9200001-1", offering_id)
    await _first_login(app_client, teacher, "FirstPass#12345") if False else None
    await _login(app_client, students[0][1], SP)
    assert (await app_client.get(f"{R}/scale")).status_code == 200                                    # students may read the scale
    assert (await app_client.put(f"{R}/scale", json=new)).status_code == 403                          # but not change it


# ====================================================================== grades are frozen when results are published
async def test_publishing_gives_each_student_a_letter_and_later_scale_changes_do_not_rewrite_it(app_client, admin_user, db_session):
    offering, students, (c1, c2), teacher = await _class(app_client, db_session, code="GF1", cnic_base=6000)
    await _as_teacher(app_client, teacher)
    await _fill(app_client, students, (c1, c2), scores=((18, 70), (3, 10), (15, 60)))            # 73.33%, 10.83%, 62.5%
    await app_client.post(f"{R}/offerings/{offering}/submit")
    await _login_admin(app_client)
    review = (await app_client.get(f"{R}/sheets/{offering}")).json()
    assert [(r["grade"], r["grade_points"]) for r in sorted(review["rows"], key=lambda r: r["roll_number"])] == [("B", 3.0), ("F", 0.0), ("C", 2.0)]       # projected before publishing
    assert {d["grade"]: d["count"] for d in review["stats"]["distribution"]} == {"B": 1, "C": 1, "F": 1}
    await app_client.post(f"{R}/sheets/{offering}/approve"); await app_client.post(f"{R}/sheets/{offering}/publish")
    for (_sid, _username, eid), letter in zip(students, ["B", "F", "C"]):
        assert (await _result(db_session, eid)).letter_grade == letter
    note = (await db_session.execute(select(Notification).where(Notification.title.like("Result published for%")))).scalars().first()
    assert "(grade " in note.message
    # the administration changes the scale afterwards: the published grades stay as they were
    await _login_admin(app_client)
    await app_client.put(f"{R}/scale", json={"entries": [{"letter": "A", "min_percent": 50, "grade_points": 4, "is_passing": True}, {"letter": "F", "min_percent": 0, "grade_points": 0, "is_passing": False}]})
    assert (await _result(db_session, students[0][2])).letter_grade == "B"


async def test_a_correction_after_publication_updates_the_frozen_grade(app_client, admin_user, db_session):
    offering, students, (c1, c2), teacher = await _class(app_client, db_session, code="GC1", n=1, cnic_base=6100)
    await _as_teacher(app_client, teacher)
    await _fill(app_client, students, (c1, c2), scores=((3, 10),))
    await app_client.post(f"{R}/offerings/{offering}/submit")
    await _login_admin(app_client)
    await app_client.post(f"{R}/sheets/{offering}/approve"); await app_client.post(f"{R}/sheets/{offering}/publish")
    assert (await _result(db_session, students[0][2])).letter_grade == "F"
    assert (await _mark(app_client, students[0][2], c2, 90, correction_reason="Script was marked against the wrong key")).status_code == 201     # (3+90)/120 = 77.5% -> B+
    assert (await _result(db_session, students[0][2])).letter_grade == "B+"
    assert any("B+" in n.message for n in (await db_session.execute(select(Notification).where(Notification.title.like("Your result for%was corrected%")))).scalars())
