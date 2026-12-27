"""The Attendance hub (11.1, as in vist_lms): needs attention, the teachers' punctuality, correction requests, locked
months."""
from __future__ import annotations

from tests.conftest import sign_in
from tests.test_attendance import _class, on_day  # noqa: F401 - the fixture is used by name


async def test_needs_attention_teachers_corrections_and_locks(client, school, make_user, on_day):  # noqa: F811
    pg, a, b, _ = await _class(client, school, make_user)
    # Friday 11th taken late (on the Monday), Thursday 10th never: both show for the office
    on_day(__import__("datetime").date(2026, 12, 14))
    assert (await client.put(f"/api/v1/attendance/sections/{pg}", json={"on": "2026-12-09", "marks": {}})).status_code == 200      # the first roll call
    assert (await client.put(f"/api/v1/attendance/sections/{pg}", json={"on": "2026-12-11", "marks": {b["id"]: "A"}})).status_code == 200
    att = (await client.get("/api/v1/attendance/attention")).json()
    mine = [x for x in att["items"] if x["section_id"] == pg]
    assert "2026-12-10" in [x["on"] for x in mine] and "2026-12-11" not in [x["on"] for x in mine] and mine[0]["class_teacher"] == "Nadia Hussain"
    t = (await client.get("/api/v1/attendance/teachers?on=2026-12-11&start=2026-12-07&end=2026-12-12")).json()
    row = next(x for x in t["sections"] if x["section_id"] == pg)
    assert row["taken"] and row["on_time"] is False                              # taken on Monday for Friday
    nadia = next(x for x in t["punctuality"] if x["name"] == "Nadia Hussain")
    assert (nadia["due"], nadia["on_time"], nadia["late"], nadia["never"]) == (6, 0, 2, 4)

    # the teacher can no longer change Thursday 3rd: she asks for a correction
    assert (await client.put(f"/api/v1/attendance/sections/{pg}", json={"on": "2026-12-03", "marks": {}})).status_code == 200   # the office took it
    assert (await client.get("/api/v1/attendance/attention")).json()["since"] == "2026-12-03"
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "EMP-0003")
    sheet = (await client.get(f"/api/v1/attendance/sections/{pg}?on=2026-12-03")).json()
    assert sheet["can_edit"] is False and sheet["can_ask"] is True
    assert (await client.post("/api/v1/attendance/corrections", json={"section_id": pg, "on": "2026-12-03", "marks": {a["id"]: "P"}, "reason": "Typed wrongly"})).status_code == 422  # nothing changes
    r = await client.post("/api/v1/attendance/corrections", json={"section_id": pg, "on": "2026-12-03", "marks": {a["id"]: "L"}, "reason": "Came at 9, marked late"})
    assert r.status_code == 201, r.text
    assert (await client.post("/api/v1/attendance/corrections", json={"section_id": pg, "on": "2026-12-03", "marks": {a["id"]: "A"}, "reason": "Again"})).status_code == 422
    assert (await client.get("/api/v1/attendance/corrections")).json()["waiting"] == 1
    assert (await client.get(f"/api/v1/attendance/sections/{pg}?on=2026-12-03")).json()["can_ask"] is False      # one is waiting
    assert (await client.post(f"/api/v1/attendance/corrections/{r.json()['id']}/decide", json={"approve": True})).status_code == 403
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "admin")

    # the office locks November... no: locks December only after it ends; November can be locked now
    assert (await client.post("/api/v1/attendance/locks", json={"month": "2026-12"})).status_code == 422
    assert (await client.post("/api/v1/attendance/locks", json={"month": "2026-11"})).status_code == 200
    assert (await client.put(f"/api/v1/attendance/sections/{pg}", json={"on": "2026-11-30", "marks": {}})).status_code == 422
    lk = (await client.get("/api/v1/attendance/locks")).json()
    assert next(m for m in lk["months"] if m["month"] == "2026-11")["locked"] is True

    # turning down needs a reason; approving changes the mark
    cid = (await client.get("/api/v1/attendance/corrections")).json()["items"][0]["id"]
    assert (await client.post(f"/api/v1/attendance/corrections/{cid}/decide", json={"approve": False})).status_code == 422
    assert (await client.post(f"/api/v1/attendance/corrections/{cid}/decide", json={"approve": True})).status_code == 200
    s = (await client.get(f"/api/v1/attendance/sections/{pg}?on=2026-12-03")).json()
    assert next(k for k in s["students"] if k["id"] == a["id"])["mark"] == "L"
    assert (await client.post(f"/api/v1/attendance/corrections/{cid}/decide", json={"approve": True})).status_code == 422          # once
    assert (await client.delete("/api/v1/attendance/locks/2026-11")).status_code == 200
