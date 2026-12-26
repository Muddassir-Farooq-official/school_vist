"""Each person's home page (audit step 2): what /api/v1/home gives each role."""
from __future__ import annotations

from tests.conftest import sign_in
from tests.school_fixtures import admit_body, photo


async def test_admin_home_setup_numbers_admissions_activity(client, school):
    h = (await client.get("/api/v1/home")).json()
    s = h["setup"]
    assert s["total"] == 7 and [x["key"] for x in s["steps"] if not x["done"]] == ["school", "subjects", "students"]   # the test school: no address, subjects or students
    assert all(x["link"] and x["how"] for x in s["steps"])
    await client.post("/api/v1/students", json=admit_body(school["places"][("Main", "Playgroup")], await photo(client)))
    await client.put("/api/v1/setup/school", json={"name": "Green Valley School", "address": "Jinnah Road"})
    h = (await client.get("/api/v1/home")).json()
    assert [x["key"] for x in h["setup"]["steps"] if not x["done"]] == ["subjects"]
    n = h["numbers"]
    assert n["students"] == 1 and n["families"] == 1 and n["new_this_month"] == 1 and n["sections"] == 6 and n["no_photo"] == 0
    assert {c["name"]: c["students"] for c in n["campuses"]} == {"Main": 1, "Girls": 0}
    assert set(h["admissions"]) == {"inquiries", "forms", "waiting_marks", "tested", "offered", "admitted"}
    assert any("Admitted 2026-001 Ali Raza" in x["summary"] for x in h["activity"]) and all(x["who"] for x in h["activity"])


async def test_other_roles_see_their_own_home(client, school, make_user):
    a = (await client.post("/api/v1/students", json=admit_body(school["places"][("Main", "Playgroup")], await photo(client)))).json()
    parent_pw = a["parent_sign_in"]["password"]
    await client.post("/api/v1/auth/logout")

    await make_user(username="EMP-0002", roles=("ACCOUNTS",))
    await sign_in(client, "EMP-0002")
    h = (await client.get("/api/v1/home")).json()
    assert "setup" not in h and "activity" not in h and h["numbers"]["students"] == 1        # the audit log is the admins'
    await client.post("/api/v1/auth/logout")

    await make_user(username="EMP-0003", roles=("TEACHER",))
    await sign_in(client, "EMP-0003")
    h = (await client.get("/api/v1/home")).json()
    assert h["teacher"] == {"to_mark": 0, "classes": []} and "numbers" not in h
    assert (await client.get(f"/api/v1/home/photo/{a['id']}")).status_code == 404            # not their child
    await client.post("/api/v1/auth/logout")

    r = await client.post("/api/v1/auth/login", json={"username": "03001112223", "password": parent_pw})
    assert r.status_code == 200
    await client.post("/api/v1/auth/change-password", json={"current_password": parent_pw, "new_password": "Family#2026x"})
    h = (await client.get("/api/v1/home")).json()
    kid = h["children"][0]
    assert kid["name"] == "Ali Raza" and kid["admission_no"] == "2026-001" and kid["class"] == "Playgroup" and kid["section"] == "A" and kid["roll_no"] == 1
    assert "numbers" not in h
    assert (await client.get(f"/api/v1/home/photo/{a['id']}")).status_code == 200            # their own child's photo
    page = await client.get("/home")
    assert page.status_code == 200 and 'id="hm-kids"' in page.text
