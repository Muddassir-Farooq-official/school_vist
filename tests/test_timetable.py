"""Timetable and diary (Phase 4b): periods, a section's week, teacher clashes, a teacher's own week, the diary for parents."""
from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import update

from tests.conftest import sign_in
from tests.test_fees import _admit


@pytest.fixture(autouse=True)
def _day(monkeypatch):
    import app.students.router as sr
    import app.timetable.router as tr
    monkeypatch.setattr(sr, "today", lambda: date(2026, 12, 14))
    monkeypatch.setattr(tr, "school_today", lambda: date(2026, 12, 14))


async def _setup(client, school, make_user):
    cls = school["classes"]["Playgroup"]["id"]
    eng = (await client.post(f"/api/v1/setup/classes/{cls}/subjects", json={"name": "English", "total_marks": 50, "pass_marks": 17})).json()["id"]
    mat = (await client.post(f"/api/v1/setup/classes/{cls}/subjects", json={"name": "Mathematics", "total_marks": 50, "pass_marks": 17})).json()["id"]
    await make_user(username="EMP-0003", roles=("TEACHER",), name="Nadia Hussain")
    r = await client.put("/api/v1/timetable/periods", json={"periods": [
        {"name": "1", "starts": "08:00", "ends": "08:40"}, {"name": "2", "starts": "08:40", "ends": "09:20"},
        {"name": "Break", "starts": "09:20", "ends": "09:40", "is_break": True}, {"name": "3", "starts": "09:40", "ends": "10:20"}]})
    assert r.status_code == 200
    ps = (await client.get("/api/v1/timetable/periods")).json()["periods"]
    nadia = (await client.get(f"/api/v1/teaching?section_id={school['places'][('Main', 'Playgroup')]}")).json()["teachers"][0]["id"]
    return cls, eng, mat, ps, nadia


async def test_periods_week_and_clashes(client, school, make_user):
    cls, eng, mat, ps, nadia = await _setup(client, school, make_user)
    assert (await client.put("/api/v1/timetable/periods", json={"periods": [{"name": "1", "starts": "08:00", "ends": "08:45"}, {"name": "2", "starts": "08:40", "ends": "09:20"}]})).status_code == 422
    a, b = school["places"][("Main", "Playgroup")], school["places"][("Girls", "Playgroup")]
    await client.put("/api/v1/teaching", json={"section_id": a, "subject_id": eng, "teacher_id": nadia})
    assert (await client.put(f"/api/v1/timetable/sections/{a}", json={"weekday": 0, "period_id": ps[0]["id"], "subject_id": eng})).status_code == 200
    assert (await client.put(f"/api/v1/timetable/sections/{a}", json={"weekday": 0, "period_id": ps[2]["id"], "subject_id": eng})).status_code == 422   # the break
    clash = await client.put(f"/api/v1/timetable/sections/{b}", json={"weekday": 0, "period_id": ps[0]["id"], "subject_id": eng, "teacher_id": nadia})
    assert clash.status_code == 409 and "already teaches Playgroup - A" in clash.json()["error"]["message"]
    assert (await client.put(f"/api/v1/timetable/sections/{b}", json={"weekday": 1, "period_id": ps[0]["id"], "subject_id": eng, "teacher_id": nadia})).status_code == 200
    week = (await client.get(f"/api/v1/timetable/sections/{a}")).json()
    assert week["rows"][0]["cells"][0]["subject"] == "English" and week["rows"][0]["cells"][0]["teacher"] == "Nadia Hussain" and week["rows"][0]["cells"][1] is None
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "EMP-0003")
    me = (await client.get("/api/v1/timetable/me")).json()
    assert me["lessons"] == 2 and me["rows"][0]["cells"][0]["section"] == "Playgroup - A" and me["rows"][0]["cells"][1]["section"] == "Playgroup - A"


async def test_diary_by_the_subject_teacher_for_parents(client, school, make_user):
    cls, eng, mat, ps, nadia = await _setup(client, school, make_user)
    pg = school["places"][("Main", "Playgroup")]
    kid = await _admit(client, pg)
    await client.put("/api/v1/teaching", json={"section_id": pg, "subject_id": eng, "teacher_id": nadia})
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "EMP-0003")
    assert [s["label"] for s in (await client.get("/api/v1/diary/sections")).json()["sections"]] == ["Playgroup - A"]
    d = (await client.get(f"/api/v1/diary?section_id={pg}")).json()
    assert [s["name"] for s in d["can_write"]] == ["English"] and d["can_note"] is False
    assert (await client.post("/api/v1/diary", json={"section_id": pg, "on": "2026-12-14", "subject_id": eng, "text": "Learn the poem on page 12."})).status_code == 200
    assert (await client.post("/api/v1/diary", json={"section_id": pg, "on": "2026-12-14", "subject_id": mat, "text": "Not hers"})).status_code == 404
    assert (await client.post("/api/v1/diary", json={"section_id": pg, "on": "2026-12-15", "subject_id": eng, "text": "Ahead"})).status_code == 422
    await client.post("/api/v1/diary", json={"section_id": pg, "on": "2026-12-14", "subject_id": eng, "text": "Learn the poem on page 12 and 13."})   # rewritten
    from app.auth.models import User
    from app.core.db import SessionLocal
    from app.core.security import hash_password
    async with SessionLocal() as s:
        await s.execute(update(User).where(User.username == "03001112223").values(password_hash=hash_password("Start#2026x"), must_change_password=False))
        await s.commit()
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "03001112223")
    mine = (await client.get("/api/v1/diary-mine")).json()["children"][0]
    assert mine["name"] == "Ali Raza" and [(e["subject"], e["text"]) for e in mine["entries"]] == [("English", "Learn the poem on page 12 and 13.")]
    assert (await client.get(f"/api/v1/timetable/sections/{pg}")).status_code == 200
    assert (await client.get(f"/api/v1/timetable/sections/{school['places'][('Main', 'Class 1')]}")).status_code == 404
    assert kid["id"]
