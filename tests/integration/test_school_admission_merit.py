"""School admissions (December 2026): only Class 11 has a merit list, of Matric 50 / entry test 30 / interview 20; every
class's entry test is passed at 33%."""
from __future__ import annotations

import pytest

from app.admission_bot import merit
from app.admission_bot import portal as P
from tests.integration.test_admission_merit import _app, _setup
from tests.integration.test_admission_portal import _programs

pytestmark = pytest.mark.asyncio
C11 = {**P.CLASS11_RULE, "seats": 2, "quotas": []}


def test_class11_aggregate_is_matric_50_test_30_interview_20():
    m = P.merit({**P.RULE_DEFAULT, **C11}, 80, None, 60, 90)
    assert m["eligible"] and m["aggregate"] == round(80 * .5 + 60 * .3 + 90 * .2, 2)
    assert [p[0] for p in m["parts"]] == ["Matric", "Entry test", "Interview"]          # no Inter for Class 11
    below = P.merit({**P.RULE_DEFAULT, **C11}, 80, None, 30, 90, test_pass=33)
    assert not below["eligible"] and "entry test needs at least 33%" in below["why"][0]
    assert P.test_passed({}, 33) is True and P.test_passed({}, 32.9) is False and P.test_passed({}, None) is None


async def test_only_class11_is_ranked_and_the_list_follows_the_marks(app_client, db_session, admin_user):
    c11, other = await _programs(db_session)
    s = await _setup(db_session, c11)
    other.school_level = 8                                            # Class 5: entry test and interview, no ranking
    su = dict(s.admission)
    su["programs"] = {str(c11.id): C11, str(other.id): {**C11}}
    s.admission = su
    await db_session.flush()
    progs = await merit.programs(db_session, s)
    assert list(progs) and all(pid == str(c11.id) for pid, _ in progs.values())

    label = next(iter(progs))
    people = [_app(1, "Ali", None, 70, test_score=80, interview_score=90), _app(2, "Sara", None, 90, test_score=40, interview_score=50),
              _app(3, "Omar", None, 95, test_score=30, interview_score=95),          # below the 33% pass mark
              _app(4, "Hina", None, 85, test_score=70)]                              # no interview marks yet
    for a in people:
        a.program = label
        db_session.add(a)
    await db_session.flush()
    st = await merit.standing(db_session, s, label)
    assert [a.name for a in st["candidates"]] == ["Ali", "Sara"]     # Ali 77.0, Sara 67.0
    why = dict((a.name, w) for a, w in st["waiting"])
    assert why["Omar"] == "below the entry test pass mark" and why["Hina"] == "no interview marks yet"


async def test_interview_marks_are_saved_and_class_rules_keep_100(app_client, db_session, admin_user):
    c11, _ = await _programs(db_session)
    await _setup(db_session, c11)
    a = _app(5, "Zain", None, 75, test_score=50)
    a.interview_slot = "i1"
    db_session.add(a)
    await db_session.flush()
    from tests.integration.test_fees import _login_admin

    await _login_admin(app_client)
    r = await app_client.put("/api/v1/admission-bot/admin/exams/results",
                             json={"results": [{"id": str(a.id), "kind": "interview", "result": "PASS", "score": "15/20"}]})
    assert r.status_code == 200, r.text
    await db_session.refresh(a)
    assert a.interview_result == "PASS" and a.interview_score == 75.0
    ex = (await app_client.get("/api/v1/admission-bot/admin/exams")).json()
    assert ex["pass_mark"] == 33
    portal = (await app_client.get("/api/v1/admission-bot/admin/portal")).json()
    assert portal["class11_rule"]["w_interview"] == 20
    assert any(p["merit"] for p in portal["programs"])
