"""The timetable wizard and its automatic maker (11.5): rules, periods a week, busy periods, a draft, publishing, the views."""
from __future__ import annotations

import random

from app.timetable.maker import Lesson, make
from tests.conftest import sign_in


# ------------------------------------------------------------------ the maker on its own
def _check(res, lessons, busy, tmax, days):
    seen, tseen, per_day = set(), set(), {}
    for sec, d, p, sub, t in res.slots:
        assert d in days and (sec, d, p) not in seen
        seen.add((sec, d, p))
        if t is not None:
            assert (t, d, p) not in tseen and (t, d, p) not in busy
            tseen.add((t, d, p))
            per_day[(t, d)] = per_day.get((t, d), 0) + 1
    assert all(n <= tmax for n in per_day.values())
    got: dict = {}
    for sec, _, _, sub, _ in res.slots:
        got[(sec, sub)] = got.get((sec, sub), 0) + 1
    for le in lessons:
        assert got.get((le.section, le.subject), 0) <= le.per_week


def test_maker_places_a_full_school_and_keeps_every_rule():
    periods = [(f"P{i}", False) for i in range(1, 5)] + [("Break", True)] + [(f"P{i}", False) for i in range(5, 9)]
    days = [0, 1, 2, 3, 4, 5]
    subjects = [("ENG", 8, 0), ("URD", 7, 0), ("MATH", 8, 0), ("SCI", 7, 1), ("ISL", 5, 0), ("PST", 4, 0), ("COMP", 4, 1), ("ART", 2, 0)]
    lessons = [Lesson(f"S{j}", sub, f"T-{sub}-{j // 4}", pw, d) for sub, pw, d in subjects for j in range(16)]
    rng = random.Random(7)
    busy = {(t, rng.randrange(6), f"P{rng.randrange(1, 9)}") for t in {le.teacher for le in lessons} for _ in range(3)}
    res = make(days, periods, lessons, busy=busy, teacher_max_per_day=7, same_subject_per_day=1, seconds=5)
    assert res.missing == 0 and len(res.slots) == 16 * 45
    _check(res, lessons, busy, 7, days)
    # a double period is two periods side by side, never across the break
    order = [p for p, _ in periods]
    for sec in ("S0", "S5"):
        sci = sorted((d, order.index(p)) for s, d, p, sub, _ in res.slots if s == sec and sub == "SCI")
        doubles = [(a, b) for a, b in zip(sci, sci[1:]) if a[0] == b[0] and b[1] == a[1] + 1]
        assert doubles and all(order[b[1]] != "Break" and order[a[1]] != "Break" for a, b in doubles)


def test_maker_says_why_when_it_cannot():
    periods = [("P1", False), ("P2", False)]
    lessons = [Lesson("S1", "ENG", "T1", 5), Lesson("S2", "ENG", "T1", 5)]        # 10 lessons, a 2-period day on 3 days = 6
    res = make([0, 1, 2], periods, lessons, teacher_max_per_day=0, same_subject_per_day=2, seconds=0.5)
    assert res.missing == 4 and "only 6 periods free" in res.unplaced[0]["why"]


# ------------------------------------------------------------------ the wizard over the API
async def _school(client, school, make_user):
    cls = school["classes"]["Playgroup"]["id"]
    eng = (await client.post(f"/api/v1/setup/classes/{cls}/subjects", json={"name": "English", "total_marks": 50, "pass_marks": 17})).json()["id"]
    mat = (await client.post(f"/api/v1/setup/classes/{cls}/subjects", json={"name": "Mathematics", "total_marks": 50, "pass_marks": 17})).json()["id"]
    await make_user(username="EMP-0003", roles=("TEACHER",), name="Nadia Hussain")
    await make_user(username="EMP-0004", roles=("TEACHER",), name="Bilal Khan")
    await client.put("/api/v1/timetable/periods", json={"periods": [
        {"name": "1", "starts": "08:00", "ends": "08:40"}, {"name": "2", "starts": "08:40", "ends": "09:20"},
        {"name": "Break", "starts": "09:20", "ends": "09:40", "is_break": True}, {"name": "3", "starts": "09:40", "ends": "10:20"}]})
    ps = (await client.get("/api/v1/timetable/periods")).json()["periods"]
    a, b = school["places"][("A", "Playgroup")], school["places"][("B", "Playgroup")]
    teachers = {t["name"]: t["id"] for t in (await client.get(f"/api/v1/teaching?section_id={a}")).json()["teachers"]}
    for sec in (a, b):
        await client.put("/api/v1/teaching", json={"section_id": sec, "subject_id": eng, "teacher_id": teachers["Nadia Hussain"]})
        await client.put("/api/v1/teaching", json={"section_id": sec, "subject_id": mat, "teacher_id": teachers["Bilal Khan"]})
    return a, b, eng, mat, ps, teachers


async def test_wizard_make_and_publish(client, school, make_user):
    a, b, eng, mat, ps, teachers = await _school(client, school, make_user)
    w = (await client.get("/api/v1/timetable/wizard")).json()
    assert w["days"] == [0, 1, 2, 3, 4, 5] and w["teaching_periods"] == 3 and w["week"] == 18 and w["steps"]["loads"] == "todo"
    assert (await client.put("/api/v1/timetable/settings", json={"days": [0, 1, 2, 3, 4], "teacher_max_per_day": 3, "same_subject_per_day": 1})).status_code == 200
    bad = await client.put("/api/v1/timetable/loads", json={"items": [{"subject_id": eng, "per_week": 3, "doubles": 2}]})
    assert bad.status_code == 422 and "need at least 4" in bad.json()["error"]["message"]
    assert (await client.put("/api/v1/timetable/loads", json={"items": [{"subject_id": eng, "per_week": 5}, {"subject_id": mat, "per_week": 6, "doubles": 1}]})).json()["changed"] == 2
    loads = (await client.get("/api/v1/timetable/loads")).json()
    pg = next(c for c in loads["classes"] if c["label"] == "Playgroup")
    assert pg["total"] == 11 and pg["sections"] == 2 and loads["week"] == 15
    # Nadia cannot teach Monday's first period
    assert (await client.put("/api/v1/timetable/busy", json={"teacher_id": teachers["Nadia Hussain"], "cells": [{"weekday": 0, "period_id": ps[0]["id"]}, {"weekday": 0, "period_id": ps[2]["id"]}]})).json()["busy"] == 1
    wl = (await client.get("/api/v1/timetable/workload")).json()
    nadia = next(t for t in wl["teachers"] if t["name"] == "Nadia Hussain")
    assert nadia["lessons"] == 10 and nadia["sections"] == 2 and nadia["busy"] == 1

    d = (await client.post("/api/v1/timetable/drafts", json={})).json()
    assert d["missing"] == 0 and d["placed"] == 22
    draft = (await client.get(f"/api/v1/timetable/drafts/{d['id']}")).json()
    assert {s["label"] for s in draft["sections"]} == {"Playgroup - A", "Playgroup - B"} and len(draft["days"]) == 5
    assert not any(x["teacher"] == "Nadia Hussain" and x["weekday"] == 0 and x["period_id"] == ps[0]["id"] for x in draft["slots"])
    assert (await client.get("/api/v1/timetable/wizard")).json()["steps"]["draft"] == "ready"
    # nothing changes on the published week until it is published
    assert all(c is None for r in (await client.get(f"/api/v1/timetable/sections/{a}")).json()["rows"] for c in r["cells"])
    pub = (await client.post(f"/api/v1/timetable/drafts/{d['id']}/publish")).json()
    assert pub == {"sections": 2, "periods": 22}
    assert (await client.post(f"/api/v1/timetable/drafts/{d['id']}/publish")).status_code == 404
    assert (await client.get("/api/v1/timetable/clashes")).json()["count"] == 0

    side = (await client.get("/api/v1/timetable/day?weekday=1")).json()
    assert len(side["sections"]) >= 2 and len(side["sections"][0]["cells"]) == 4
    free = (await client.get(f"/api/v1/timetable/free?weekday=0&period_id={ps[0]['id']}")).json()
    assert "Nadia Hussain" not in [t["name"] for t in free["teachers"]] and free["busy"] == 1

    # a manual change the rules do not allow shows on Check clashes
    week = (await client.get(f"/api/v1/timetable/sections/{a}")).json()
    taken = next((r, i) for r in week["rows"] if not r["is_break"] for i, c in enumerate(r["cells"]) if c and c["subject"] == "English")
    await client.put(f"/api/v1/timetable/sections/{a}", json={"weekday": taken[1], "period_id": taken[0]["id"], "subject_id": None})
    c = (await client.get("/api/v1/timetable/clashes")).json()
    assert c["count"] == 1 and "English in Playgroup - A: 4 periods a week, 5 set." in c["items"][0]["text"]


async def test_only_school_admins_make_and_publish(client, school, make_user):
    await make_user(username="EMP-0010", roles=("PRINCIPAL",))
    await sign_in(client, "EMP-0010")
    assert (await client.get("/api/v1/timetable/wizard")).status_code == 200
    assert (await client.post("/api/v1/timetable/drafts", json={})).status_code == 403
    assert (await client.put("/api/v1/timetable/settings", json={"days": [0], "teacher_max_per_day": 0, "same_subject_per_day": 1})).status_code == 403
