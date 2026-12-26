"""School setup (Phase 0c): admins only; the class ladder, groups, subjects with marks, sessions and sections."""
from __future__ import annotations

from tests.conftest import sign_in


async def _admin(client, make_user, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "two_factor_for_admins", False)
    await make_user(username="ADMIN", roles=("ADMIN",))
    await sign_in(client, "admin")


async def test_only_admins(client, make_user):
    await make_user(roles=("PRINCIPAL",))
    await sign_in(client)
    assert (await client.get("/api/v1/setup")).status_code == 403
    assert (await client.post("/api/v1/setup/campuses", json={"name": "Main"})).status_code == 403
    assert "not part of your role" in (await client.get("/admin/setup")).text


async def test_a_school_set_up_from_empty(client, make_user, monkeypatch):
    await _admin(client, make_user, monkeypatch)
    first = (await client.get("/api/v1/setup")).json()
    assert first["missing"] == ["the school's name", "at least one campus", "the current session", "the classes"]
    assert (await client.put("/api/v1/setup/school", json={"name": "Green Valley School", "email": "nope"})).status_code == 422
    assert (await client.put("/api/v1/setup/school", json={"name": "Green  Valley School", "board": "FBISE"})).status_code == 200
    main = (await client.post("/api/v1/setup/campuses", json={"name": "Main Campus"})).json()["id"]
    assert (await client.post("/api/v1/setup/campuses", json={"name": "main campus"})).status_code == 409
    s1 = (await client.post("/api/v1/setup/sessions", json={"starts_on": "2026-08-01", "ends_on": "2027-06-30"})).json()
    assert s1["name"] == "2026-27"
    clash = await client.post("/api/v1/setup/sessions", json={"starts_on": "2027-06-01", "ends_on": "2028-05-31"})
    assert clash.status_code == 409 and "overlap" in clash.json()["error"]["message"]
    for name, stage in (("KG", "EARLY"), ("Grade 1", "PRIMARY"), ("Grade 9", "SSC1"), ("O1", "O_LEVEL")):
        assert (await client.post("/api/v1/setup/classes", json={"name": name, "stage": stage})).status_code == 201
    data = (await client.get("/api/v1/setup")).json()
    assert data["school"]["name"] == "Green Valley School" and data["sessions"][0]["is_current"] is True
    kg, g1, g9, o1 = data["classes"]
    assert [kg["next_class_id"], g1["next_class_id"], g9["next_class_id"], o1["next_class_id"]] == [g1["id"], g9["id"], o1["id"], None]
    assert [g["name"] for g in g9["groups"]] == ["Science", "Arts", "Computer Science"]          # the ready-made list
    sci = g9["groups"][0]["id"]

    # subjects: total, pass and practical marks, for the class or one group
    ok = await client.post(f"/api/v1/setup/classes/{g9['id']}/subjects", json={"name": "Physics", "group_id": sci, "total_marks": 75, "pass_marks": 25, "practical_marks": 15})
    assert ok.status_code == 201
    assert (await client.post(f"/api/v1/setup/classes/{g9['id']}/subjects", json={"name": "English", "total_marks": 75, "pass_marks": 25})).status_code == 201
    assert (await client.post(f"/api/v1/setup/classes/{g9['id']}/subjects", json={"name": "english", "total_marks": 75, "pass_marks": 25})).status_code == 409
    bad = await client.post(f"/api/v1/setup/classes/{g9['id']}/subjects", json={"name": "Maths", "total_marks": 75, "pass_marks": 80})
    assert bad.status_code == 422 and "more than the total" in bad.json()["error"]["message"]
    assert (await client.post(f"/api/v1/setup/classes/{g9['id']}/subjects", json={"name": "Chem", "total_marks": 75, "practical_marks": 75})).status_code == 422
    other = await client.post(f"/api/v1/setup/classes/{kg['id']}/subjects", json={"name": "Physics", "group_id": sci})
    assert other.status_code == 422                                                              # a group of another class

    # sections A, B, C per campus; fewer removes the last ones
    r = await client.put("/api/v1/setup/sections", json={"session_id": s1["id"], "campus_id": main, "class_id": g9["id"], "group_id": sci, "count": 3})
    assert r.json()["letters"] == ["A", "B", "C"]
    r = await client.put("/api/v1/setup/sections", json={"session_id": s1["id"], "campus_id": main, "class_id": g9["id"], "group_id": sci, "count": 2})
    assert r.json()["letters"] == ["A", "B"]
    assert (await client.delete(f"/api/v1/setup/campuses/{main}")).status_code == 409             # it has sections
    data = (await client.get("/api/v1/setup")).json()
    assert len(data["sections"]) == 2

    # a new session copies the sections; making it current moves the badge
    s2 = (await client.post("/api/v1/setup/sessions", json={"starts_on": "2027-08-01", "ends_on": "2028-06-30"})).json()
    assert (await client.post(f"/api/v1/setup/sessions/{s2['id']}/copy-sections", json={"from_session_id": s1["id"]})).json()["copied"] == 2
    assert (await client.post(f"/api/v1/setup/sessions/{s2['id']}/copy-sections", json={"from_session_id": s1["id"]})).json()["copied"] == 0
    await client.post(f"/api/v1/setup/sessions/{s2['id']}/current")
    cur = [s["name"] for s in (await client.get("/api/v1/setup")).json()["sessions"] if s["is_current"]]
    assert cur == ["2027-28"]


async def test_the_ladder(client, make_user, monkeypatch):
    await _admin(client, make_user, monkeypatch)
    ids = [(await client.post("/api/v1/setup/classes", json={"name": n, "stage": "PRIMARY"})).json()["id"] for n in ("One", "Two", "Three")]
    loop = await client.patch(f"/api/v1/setup/classes/{ids[2]}", json={"name": "Three", "stage": "PRIMARY", "next_class_id": ids[0]})
    assert loop.status_code == 422 and "loop" in loop.json()["error"]["message"]
    assert (await client.put("/api/v1/setup/classes/order", json={"class_ids": [ids[2], ids[0], ids[1]]})).status_code == 200
    c = {x["name"]: x for x in (await client.get("/api/v1/setup")).json()["classes"]}
    assert c["Three"]["next_class_id"] == ids[0] and c["One"]["next_class_id"] == ids[1] and c["Two"]["next_class_id"] is None
    assert (await client.delete(f"/api/v1/setup/classes/{ids[0]}")).status_code == 204
    c = {x["name"]: x for x in (await client.get("/api/v1/setup")).json()["classes"]}
    assert c["Three"]["next_class_id"] == ids[1]                                                  # the gap closes
    log = (await client.get("/api/v1/audit", params={"action": "setup.class"})).json()
    assert log["total"] == 5 and log["items"][0]["summary"] == "Class removed: One"


async def test_demo_seed_builds_a_full_school(monkeypatch, tmp_path):
    from sqlalchemy import func, select

    from app.core.config import settings
    from app.core.db import SessionLocal
    from app.school.models import SchoolClass, Section, Subject
    from app.students.models import Family, Student
    from scripts.seed_demo import main

    monkeypatch.setattr(settings, "storage_local_path", str(tmp_path))
    assert await main() == 0
    async with SessionLocal() as s:
        assert (await s.execute(select(func.count()).select_from(SchoolClass))).scalar_one() == 15
        assert (await s.execute(select(func.count()).select_from(Section))).scalar_one() == 53
        practical = (await s.execute(select(Subject).where(Subject.practical_marks > 0))).scalars().all()
        assert practical and all(x.practical_marks < x.total_marks for x in practical)
        assert (await s.execute(select(func.count()).select_from(Student))).scalar_one() == 106
        ayesha = (await s.execute(select(Student).where(Student.admission_no == "2026-001"))).scalar_one()
        assert ayesha.full_name == "Ayesha Tariq" and ayesha.user_id is not None
        tariq = await s.get(Family, ayesha.family_id)
        assert tariq and tariq.mobile == "03001234567" and tariq.parent_user_id is not None
    assert len(list((tmp_path / "photos").iterdir())) == 106 + 8
    assert await main() == 0                                    # a second run adds nothing
    assert await main() == 0                                                                      # running it again adds nothing
