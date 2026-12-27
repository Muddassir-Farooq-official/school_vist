"""Dropdown lists (11.6): ready-made lists, a school admin changes or resets one, everyone reads them, forms are tagged."""
from __future__ import annotations

from tests.conftest import sign_in


async def test_ready_made_change_and_reset(client, school, make_user):
    r = (await client.get("/api/v1/choices?keys=religion,heard,nope")).json()["lists"]
    assert set(r) == {"religion", "heard"} and r["religion"][0] == "Islam"
    all_ = (await client.get("/api/v1/choices/all")).json()
    assert all_["can_change"] and not next(x for x in all_["items"] if x["key"] == "designation")["custom"]
    bad = await client.put("/api/v1/choices/religion", json={"values": ["  ", ""]})
    assert bad.status_code == 422
    saved = await client.put("/api/v1/choices/designation", json={"values": ["Teacher", "teacher", "  Hifz teacher ", "Qari"]})
    assert saved.json()["values"] == ["Teacher", "Hifz teacher", "Qari"]                      # one of each, spaces trimmed, in order
    assert (await client.get("/api/v1/choices?keys=designation")).json()["lists"]["designation"] == ["Teacher", "Hifz teacher", "Qari"]
    assert next(x for x in (await client.get("/api/v1/choices/all")).json()["items"] if x["key"] == "designation")["custom"]
    assert (await client.put("/api/v1/choices/nope", json={"values": ["x"]})).status_code == 404
    back = (await client.post("/api/v1/choices/designation/reset")).json()["values"]
    assert back[0] == "Teacher" and "Qari" not in back

    # a teacher reads the lists (to fill forms) but cannot change them
    await make_user(username="EMP-0009", roles=("TEACHER",))
    await sign_in(client, "EMP-0009")
    assert (await client.get("/api/v1/choices?keys=holiday")).status_code == 200
    assert (await client.put("/api/v1/choices/holiday", json={"values": ["Eid"]})).status_code == 403
    assert (await client.get("/api/v1/choices/all")).status_code == 403


async def test_forms_use_the_lists(client, school):
    page = (await client.get("/staff/new", headers={"Accept": "text/html"})).text
    assert 'data-choices="designation"' in page and 'data-choices="qualification"' in page and 'data-choices="staff_leaving"' in page
    st = (await client.get("/students/new", headers={"Accept": "text/html"})).text
    assert 'data-choices="religion"' in st and 'data-choices="student_leaving"' in st and "lv-reasons" not in st
    assert 'data-choices="heard"' in (await client.get("/admissions/new", headers={"Accept": "text/html"})).text
    assert (await client.get("/admin/lists", headers={"Accept": "text/html"})).status_code == 200
