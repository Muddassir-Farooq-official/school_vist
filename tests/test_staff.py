"""Staff records and staff attendance (Phase 5a): adding staff with a sign-in, roles, leaving, the daily register,
leave against the yearly quota."""
from __future__ import annotations

from datetime import date

import pytest

from tests.conftest import sign_in


@pytest.fixture(autouse=True)
def _day(monkeypatch):
    import app.staff.router as st
    import app.students.router as sr
    monkeypatch.setattr(sr, "today", lambda: date(2026, 12, 14))
    monkeypatch.setattr(st, "school_today", lambda: date(2026, 12, 14))


async def test_add_staff_roles_password_and_leaving(client, school):
    opts = (await client.get("/api/v1/staff/options")).json()
    assert opts["next_code"] == "EMP-0001" and opts["can_change"]
    bad = await client.post("/api/v1/staff", json={"full_name": "Nadia Hussain", "roles": []})
    assert bad.status_code == 422
    r = await client.post("/api/v1/staff", json={"full_name": "Nadia  Hussain", "designation": "Teacher", "cnic": "1310112345671", "mobile": "0300 1112223",
                                                  "joined_on": "2025-08-01", "roles": ["TEACHER"], "leave_quota": 12})
    assert r.status_code == 200, r.text
    nadia = r.json()
    assert nadia["code"] == "EMP-0001" and len(nadia["password"]) == 9
    assert (await client.post("/api/v1/staff", json={"code": "emp-0001", "full_name": "Someone", "roles": ["TEACHER"]})).status_code == 409
    one = (await client.get(f"/api/v1/staff/{nadia['id']}")).json()
    assert one["name"] == "Nadia Hussain" and one["cnic"] == "13101-1234567-1" and one["mobile"] == "03001112223" and one["leave_quota"] == 12
    me = (await client.get("/api/v1/staff")).json()["items"]
    admin_id = next(x["id"] for x in me if x["code"] == "ADMIN")
    # the only school admin can't lose the role, or mark themselves as left
    assert (await client.put(f"/api/v1/staff/{admin_id}", json={"full_name": "Test Person", "roles": ["PRINCIPAL"]})).status_code == 422
    assert (await client.post(f"/api/v1/staff/{admin_id}/left", json={"left_on": "2026-12-14"})).status_code == 422
    # the new teacher signs in with the first password, then must choose their own
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "EMP-0001", nadia["password"])
    assert (await client.get("/api/v1/staff")).status_code == 403
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "admin")
    assert (await client.put(f"/api/v1/staff/{nadia['id']}", json={"full_name": "Nadia Hussain", "roles": ["TEACHER", "ACCOUNTS"], "joined_on": "2025-08-01"})).status_code == 200
    assert (await client.get(f"/api/v1/staff/{nadia['id']}")).json()["roles"] == ["ACCOUNTS", "TEACHER"]
    assert (await client.post(f"/api/v1/staff/{nadia['id']}/left", json={"left_on": "2025-07-01"})).status_code == 422
    assert (await client.post(f"/api/v1/staff/{nadia['id']}/left", json={"left_on": "2026-12-10", "reason": "Moved city"})).status_code == 200
    await client.post("/api/v1/auth/logout")
    assert (await client.post("/api/v1/auth/login", json={"username": "EMP-0001", "password": nadia["password"]})).status_code in (401, 403)
    await sign_in(client, "admin")
    lst = (await client.get("/api/v1/staff?show=left")).json()
    assert [x["code"] for x in lst["items"]] == ["EMP-0001"] and lst["counts"] == {"active": 1, "left": 1}
    back = (await client.post(f"/api/v1/staff/{nadia['id']}/back")).json()
    assert back["code"] == "EMP-0001"
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "EMP-0001", back["password"])


async def test_staff_register_and_leave_quota(client, school):
    nid = (await client.post("/api/v1/staff", json={"full_name": "Nadia Hussain", "roles": ["TEACHER"], "joined_on": "2025-08-01", "leave_quota": 2})).json()["id"]
    day = (await client.get("/api/v1/staff-attendance/day?on=2026-12-14")).json()
    assert not day["taken"] and {p["name"] for p in day["people"]} == {"Test Person", "Nadia Hussain"} and all(p["mark"] == "P" for p in day["people"])
    assert (await client.put("/api/v1/staff-attendance/day", json={"on": "2026-12-15", "marks": []})).status_code == 422      # not yet
    assert (await client.put("/api/v1/staff-attendance/day", json={"on": "2026-12-13", "marks": []})).status_code == 422      # a Sunday
    for d, m in (("2026-12-01", "V"), ("2026-12-02", "V"), ("2026-12-03", "V"), ("2026-12-04", "A"), ("2026-12-05", "L"), ("2026-12-14", "L")):
        r = await client.put("/api/v1/staff-attendance/day", json={"on": d, "marks": [{"user_id": nid, "mark": m, "note": "x"}]})
        assert r.status_code == 200, r.text
    day = (await client.get("/api/v1/staff-attendance/day?on=2026-12-14")).json()
    assert day["taken"] and next(p for p in day["people"] if p["id"] == nid)["mark"] == "L"
    reg = (await client.get("/api/v1/staff-attendance/register?month=2026-12")).json()
    row = next(p for p in reg["people"] if p["id"] == nid)
    assert (row["absent"], row["late"], row["leave"]) == (1, 2, 3)
    assert row["days"][0] == "V" and row["days"][5] == "-" and row["days"][6] == "?" and row["days"][20] == ""     # Sunday, not taken, not yet
    from app.core.db import SessionLocal
    from app.staff.router import leave_split
    import uuid
    async with SessionLocal() as s:
        split = await leave_split(s, uuid.UUID(nid), 2, date(2026, 12, 1), date(2026, 12, 31))
    assert split == {"leave": 3, "paid": 2, "unpaid": 1, "quota_left_after": 0}
    one = (await client.get(f"/api/v1/staff/{nid}")).json()["attendance"]
    assert one["quota_left"] == 0 and one["absent"] == 1


async def test_support_staff_without_a_sign_in(client, school):
    assert (await client.post("/api/v1/staff", json={"full_name": "Akram", "signs_in": False, "roles": ["TEACHER"]})).status_code == 422
    r = (await client.post("/api/v1/staff", json={"full_name": "Muhammad Akram", "designation": "Guard", "signs_in": False, "roles": []})).json()
    assert r["password"] is None
    lst = (await client.get("/api/v1/staff")).json()["items"]
    akram = next(x for x in lst if x["name"] == "Muhammad Akram")
    assert akram["roles"] == [] and akram["signs_in"] is False
    assert (await client.post(f"/api/v1/staff/{r['id']}/password")).status_code == 422
    day = (await client.get("/api/v1/staff-attendance/day?on=2026-12-14")).json()
    assert "Muhammad Akram" in {p["name"] for p in day["people"]}
    # later the guard gets a sign-in (as a teacher, say): a first password comes back
    ch = (await client.put(f"/api/v1/staff/{r['id']}", json={"full_name": "Muhammad Akram", "signs_in": True, "roles": ["TEACHER"]})).json()
    assert ch["password"] and ch["code"] == r["code"]
    await client.post("/api/v1/auth/logout")
    await sign_in(client, r["code"], ch["password"])
