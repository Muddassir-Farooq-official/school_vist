"""Attendance (Phase 3): class teachers, Sundays and holidays, the daily roll call, who may change it, registers, parents."""
from __future__ import annotations

from datetime import date

import pytest

from tests.conftest import sign_in
from tests.test_fees import _admit


@pytest.fixture
def on_day(monkeypatch):
    import app.attendance.router as ar
    import app.students.router as sr

    def set_day(d: date):
        monkeypatch.setattr(ar, "school_today", lambda d=d: d)
        monkeypatch.setattr(sr, "today", lambda d=d: d)
    set_day(date(2026, 12, 14))            # a Monday
    return set_day


async def _class(client, school, make_user):
    pg = school["places"][("Main", "Playgroup")]
    a = await _admit(client, pg, dob="2019-01-01")
    b = await _admit(client, pg, name="Sara Raza", b_form="17301-1234567-2", dob="2020-06-01")
    t = await make_user(username="EMP-0003", roles=("TEACHER",), name="Nadia Hussain")
    setup = (await client.get("/api/v1/attendance/setup")).json()
    assert setup["teachers"][0]["name"] == "Nadia Hussain"
    assert (await client.put("/api/v1/attendance/class-teacher", json={"section_id": pg, "user_id": setup["teachers"][0]["id"]})).status_code == 200
    return pg, a, b, t


async def test_roll_call_by_the_class_teacher(client, school, make_user, on_day):
    pg, a, b, _ = await _class(client, school, make_user)
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "EMP-0003")
    d = (await client.get("/api/v1/attendance/day")).json()
    assert [x["id"] for x in d["sections"]] == [pg] and d["sections"][0]["taken"] is False and d["closed"] == ""
    sheet = (await client.get(f"/api/v1/attendance/sections/{pg}")).json()
    assert [k["mark"] for k in sheet["students"]] == ["P", "P"] and sheet["can_edit"]           # everyone starts present
    r = await client.put(f"/api/v1/attendance/sections/{pg}", json={"on": "2026-12-14", "marks": {b["id"]: "A"}})
    assert r.json()["counts"] == {"P": 1, "A": 1, "L": 0, "V": 0}
    assert (await client.get("/api/v1/attendance/day")).json()["sections"][0]["taken"] is True
    # another section is not hers
    other = school["places"][("Main", "Class 1")]
    assert (await client.get(f"/api/v1/attendance/sections/{other}")).status_code == 404
    # Sunday, the future, and three school days back are refused for a teacher
    assert "Sunday" in (await client.put(f"/api/v1/attendance/sections/{pg}", json={"on": "2026-12-13", "marks": {}})).json()["error"]["message"]
    assert (await client.put(f"/api/v1/attendance/sections/{pg}", json={"on": "2026-12-15", "marks": {}})).status_code == 422
    assert (await client.put(f"/api/v1/attendance/sections/{pg}", json={"on": "2026-12-09", "marks": {}})).status_code == 403
    assert (await client.put(f"/api/v1/attendance/sections/{pg}", json={"on": "2026-12-11", "marks": {}})).status_code == 200   # Friday: 2 school days back
    # the register and the student's summary
    reg = (await client.get(f"/api/v1/attendance/register?section_id={pg}&month=2026-12")).json()
    sara = next(x for x in reg["rows"] if x["name"] == "Sara Raza")
    assert reg["days"][-1] == "2026-12-14" and "2026-12-13" not in reg["days"] and sara["absent"] == 1 and sara["present"] == 1 and sara["percent"] == 50
    s = (await client.get(f"/api/v1/attendance/students/{b['id']}")).json()
    assert s["today"] == "A" and s["month"]["absent"] == 1 and s["away"][0]["on"] == "2026-12-14"


async def test_holidays_and_the_office(client, school, make_user, on_day):
    pg, a, b, _ = await _class(client, school, make_user)
    r = await client.post("/api/v1/attendance/holidays", json={"name": "Winter break", "starts_on": "2026-12-21", "ends_on": "2026-12-31"})
    assert r.status_code == 201
    on_day(date(2026, 12, 22))
    assert (await client.get("/api/v1/attendance/day")).json()["closed"] == "Winter break"
    assert (await client.put(f"/api/v1/attendance/sections/{pg}", json={"on": "2026-12-22", "marks": {}})).status_code == 422
    reg = (await client.get(f"/api/v1/attendance/register?section_id={pg}&month=2026-12")).json()
    assert "2026-12-21" not in reg["days"] and reg["days"][-1] == "2026-12-19"
    # the office can correct an old day; the home shows today's numbers
    assert (await client.put(f"/api/v1/attendance/sections/{pg}", json={"on": "2026-12-01", "marks": {a["id"]: "L"}})).status_code == 200
    on_day(date(2026, 12, 14))
    await client.put(f"/api/v1/attendance/sections/{pg}", json={"on": "2026-12-14", "marks": {a["id"]: "A"}})
    h = (await client.get("/api/v1/home")).json()["attendance"]
    assert h["taken"] == 1 and h["absent"] == 1 and h["percent"] == 50 and h["not_taken_count"] == 0       # empty sections are not asked


async def test_parents_see_their_child_only(client, school, make_user, on_day):
    pg, a, b, _ = await _class(client, school, make_user)
    await client.put(f"/api/v1/attendance/sections/{pg}", json={"on": "2026-12-14", "marks": {a["id"]: "V"}})
    from sqlalchemy import update

    from app.auth.models import User
    from app.core.db import SessionLocal
    from app.core.security import hash_password
    async with SessionLocal() as s:
        await s.execute(update(User).where(User.username == "03001112223").values(password_hash=hash_password("Start#2026x"), must_change_password=False))
        await s.commit()
    other = await _admit(client, school["places"][("Main", "Class 1")], name="Other Kid", b_form="17301-1234567-7", cnic="17301-7654321-8",
                         mobile="0300-7778889", previous_school="City School")
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "03001112223")
    card = (await client.get("/api/v1/home")).json()["children"]
    assert {c["name"]: c["attendance"]["today"] for c in card} == {"Ali Raza": "V", "Sara Raza": "P"}
    assert (await client.get(f"/api/v1/attendance/students/{a['id']}")).status_code == 200
    assert (await client.get(f"/api/v1/attendance/students/{other['id']}")).status_code == 404
    assert (await client.get("/api/v1/attendance/day")).status_code == 403
