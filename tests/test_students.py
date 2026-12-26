"""Students (Phase 1a): admission numbers, families by CNIC, sign-ins, photos, roll numbers, who may do what."""
from __future__ import annotations

import io

import pytest

from tests.conftest import sign_in


def jpeg(w=300, h=360, fmt="JPEG") -> bytes:
    from PIL import Image

    b = io.BytesIO()
    Image.new("RGB", (w, h), (120, 160, 200)).save(b, fmt)
    return b.getvalue()


@pytest.fixture
async def school(client, make_user, monkeypatch, tmp_path):
    """A school with two campuses, the current session 2026-27, Playgroup, Class 1 and Class 9 (Science), sections A."""
    from app.core.config import settings

    monkeypatch.setattr(settings, "two_factor_for_admins", False)
    monkeypatch.setattr(settings, "storage_local_path", str(tmp_path))
    await make_user(username="ADMIN", roles=("ADMIN",))
    await sign_in(client, "admin")
    await client.put("/api/v1/setup/school", json={"name": "Green Valley School"})
    main = (await client.post("/api/v1/setup/campuses", json={"name": "Main"})).json()["id"]
    girls = (await client.post("/api/v1/setup/campuses", json={"name": "Girls"})).json()["id"]
    sess = (await client.post("/api/v1/setup/sessions", json={"starts_on": "2026-04-01", "ends_on": "2027-03-31", "is_current": True})).json()["id"]
    for name, stage in (("Playgroup", "EARLY"), ("Class 1", "PRIMARY"), ("Class 9", "SSC1")):
        assert (await client.post("/api/v1/setup/classes", json={"name": name, "stage": stage})).status_code == 201
    setup = (await client.get("/api/v1/setup")).json()
    cls = {c["name"]: c for c in setup["classes"]}
    science = next(g["id"] for g in cls["Class 9"]["groups"] if g["name"] == "Science")
    for campus in (main, girls):
        for c in ("Playgroup", "Class 1"):
            await client.put("/api/v1/setup/sections", json={"session_id": sess, "campus_id": campus, "class_id": cls[c]["id"], "group_id": None, "count": 1})
        await client.put("/api/v1/setup/sections", json={"session_id": sess, "campus_id": campus, "class_id": cls["Class 9"]["id"], "group_id": science, "count": 1})
    opts = (await client.get("/api/v1/students/options")).json()
    places = {(s["campus"], s["class"]): s["id"] for s in opts["sections"]}
    return {"main": main, "girls": girls, "places": places, "classes": cls}


async def photo(client) -> str:
    r = await client.post("/api/v1/students/photos", files={"file": ("p.jpg", jpeg(), "image/jpeg")})
    assert r.status_code == 201, r.text
    return r.json()["photo"]


def admit_body(section, photo_name, *, name="Ali Raza", b_form="17301-1234567-1", cnic="17301-7654321-3", mobile="0300-1112223", **kw):
    student = {"full_name": name, "gender": "M", "date_of_birth": "2019-05-04", "b_form": b_form, "photo": photo_name,
               "previous_school": kw.pop("previous_school", "")}
    family = {"guardian_cnic": cnic, "father_name": kw.pop("father", "Raza Khan"), "mobile": mobile}
    return {"student": student, "family": family, "section_id": section, **kw}


async def test_admit_numbers_family_and_parent_sign_in(client, school):
    pg = school["places"][("Main", "Playgroup")]
    r = await client.post("/api/v1/students", json=admit_body(pg, await photo(client)))
    assert r.status_code == 201, r.text
    first = r.json()
    assert first["admission_no"] == "2026-001" and first["roll_no"] == 1 and first["new_family"] is True
    assert first["parent_sign_in"]["username"] == "03001112223" and len(first["parent_sign_in"]["password"]) == 9
    assert first["student_sign_in"] is None                                    # the school has not switched it on

    # the sister, same CNIC: same family, the parent's sign-in is not made again, the next number
    c1 = school["places"][("Main", "Class 1")]
    r = await client.post("/api/v1/students", json=admit_body(c1, await photo(client), name="Sara Raza", b_form="17301-1234567-2",
                                                              previous_school="Little Stars"))
    second = r.json()
    assert second["admission_no"] == "2026-002" and second["new_family"] is False and second["parent_sign_in"] is None
    assert second["siblings"] == ["2026-001 Ali Raza"]
    look = (await client.get("/api/v1/students/families/lookup?cnic=1730176543213")).json()["family"]
    assert sorted(c["admission_no"] for c in look["children"]) == ["2026-001", "2026-002"]

    # the parent can sign in with the first password and must choose their own
    pw = first["parent_sign_in"]["password"]
    await client.post("/api/v1/auth/logout")
    me = await client.post("/api/v1/auth/login", json={"username": "0300-1112223", "password": pw})
    assert me.status_code == 200 and me.json()["must_change_password"] is True and "PARENT" in me.json()["roles"]


async def test_what_is_required(client, school):
    c1 = school["places"][("Main", "Class 1")]
    p = await photo(client)
    r = await client.post("/api/v1/students", json=admit_body(c1, p))
    assert r.status_code == 422 and "previous school" in r.json()["error"]["message"]
    assert "photo" in (await client.post("/api/v1/students", json=admit_body(c1, "", previous_school="X"))).json()["error"]["message"]
    assert "B-Form" in (await client.post("/api/v1/students", json=admit_body(c1, p, b_form="123", previous_school="X"))).json()["error"]["message"]
    assert "CNIC" in (await client.post("/api/v1/students", json=admit_body(c1, p, cnic="1", previous_school="X"))).json()["error"]["message"]
    assert "mobile" in (await client.post("/api/v1/students", json=admit_body(c1, p, mobile="12345", previous_school="X"))).json()["error"]["message"]
    ok = await client.post("/api/v1/students", json=admit_body(c1, p, previous_school="X"))
    assert ok.status_code == 201
    again = await client.post("/api/v1/students", json=admit_body(c1, await photo(client), name="Other", previous_school="X"))
    assert again.status_code == 409 and "2026-001 Ali Raza" in again.json()["error"]["message"]


async def test_photos_are_checked(client, school):
    assert (await client.post("/api/v1/students/photos", files={"file": ("a.txt", b"hello", "text/plain")})).status_code == 422
    assert "too small" in (await client.post("/api/v1/students/photos", files={"file": ("s.jpg", jpeg(50, 50), "image/jpeg")})).json()["error"]["message"]
    r = await client.post("/api/v1/students/photos", files={"file": ("big.png", jpeg(1600, 2000, "PNG"), "image/png")})
    from PIL import Image

    from app.students.service import photo_path

    img = Image.open(photo_path(r.json()["photo"]))
    assert img.format == "JPEG" and max(img.size) == 600


async def test_section_full_rolls_and_renumber(client, school):
    from app.core.db import SessionLocal
    from app.school.models import Section

    pg = school["places"][("Main", "Playgroup")]
    async with SessionLocal() as db:
        (await db.get(Section, __import__("uuid").UUID(pg))).capacity = 2
        await db.commit()
    for i, (n, b) in enumerate((("Zara", "1"), ("Bilal", "2"))):
        r = await client.post("/api/v1/students", json=admit_body(pg, await photo(client), name=n, b_form=f"17301-123456{b}-1", cnic=f"17301-765432{b}-3",
                                                                  mobile=f"030011122{i}{i}"))
        assert r.json()["roll_no"] == i + 1
    full = await client.post("/api/v1/students", json=admit_body(pg, await photo(client), name="Hamza", b_form="17301-1234563-1", cnic="17301-7654323-3", mobile="03001112244"))
    assert full.status_code == 409 and full.json()["error"]["details"] == {"section_full": True}
    body = admit_body(pg, await photo(client), name="Hamza", b_form="17301-1234563-1", cnic="17301-7654323-3", mobile="03001112244", over_capacity=True)
    assert (await client.post("/api/v1/students", json=body)).json()["roll_no"] == 3
    assert (await client.post(f"/api/v1/students/sections/{pg}/renumber", json={"order": "name"})).json()["students"] == 3
    rows = (await client.get(f"/api/v1/students?section_id={pg}")).json()["items"]
    assert [(s["roll_no"], s["full_name"]) for s in rows] == [(1, "Bilal"), (2, "Hamza"), (3, "Zara")]
    assert (await client.get("/api/v1/students?q=zar")).json()["total"] == 1
    assert (await client.get("/api/v1/students?q=7654323")).json()["items"][0]["full_name"] == "Hamza"        # by the father's CNIC


async def test_change_section_and_family(client, school):
    pg, pg_girls = school["places"][("Main", "Playgroup")], school["places"][("Girls", "Playgroup")]
    a = (await client.post("/api/v1/students", json=admit_body(pg, await photo(client)))).json()
    s = (await client.get(f"/api/v1/students/{a['id']}")).json()
    assert s["section"] == "Playgroup - A" and s["campus"] == "Main" and s["parent_username"] == "03001112223"
    body = {"student": {**{k: s[k] for k in ("full_name", "gender", "date_of_birth", "b_form", "religion", "nationality", "blood_group",
                                            "medical_notes", "previous_school", "previous_class", "previous_result")}, "photo": "", "blood_group": "B+"},
            "family": {**{k: s["family"][k] for k in ("guardian_cnic", "father_name", "guardian_relation", "guardian_name", "mother_name", "mother_cnic",
                                                     "mobile", "mobile2", "address")}, "address": "House 4, Jinnahabad"},
            "section_id": pg_girls}
    r = await client.put(f"/api/v1/students/{a['id']}", json=body)
    assert r.status_code == 200 and "blood group" in r.json()["changed"] and "address" in r.json()["changed"]
    s = (await client.get(f"/api/v1/students/{a['id']}")).json()
    assert s["campus"] == "Girls" and s["roll_no"] == 1 and s["blood_group"] == "B+"
    body["family"]["guardian_cnic"] = "17301-9999999-9"                              # the CNIC was typed wrongly at admission
    body["section_id"] = pg_girls
    await client.put(f"/api/v1/students/{a['id']}", json=body)
    assert (await client.get("/api/v1/students/families/lookup?cnic=17301-7654321-3")).json()["family"] is None   # the empty family went
    audit = (await client.get("/api/v1/audit?action=students.change")).json()
    assert audit["total"] == 2


async def test_sign_ins_from_the_profile(client, school):
    pg = school["places"][("Main", "Playgroup")]
    a = (await client.post("/api/v1/students", json=admit_body(pg, await photo(client)))).json()
    assert (await client.post(f"/api/v1/students/{a['id']}/sign-in", json={"who": "student"})).status_code == 422   # school has it off
    await client.put("/api/v1/setup/school", json={"name": "Green Valley School", "students_sign_in": True})
    made = (await client.post(f"/api/v1/students/{a['id']}/sign-in", json={"who": "student"})).json()
    assert made["username"] == "2026-001" and made["password"]
    again = (await client.post(f"/api/v1/students/{a['id']}/sign-in", json={"who": "parent"})).json()
    assert again["username"] == "03001112223" and again["password"] != a["parent_sign_in"]["password"]
    old = await client.post("/api/v1/auth/login", json={"username": "03001112223", "password": a["parent_sign_in"]["password"]})
    assert old.status_code == 401
    # new admissions now get a student sign-in too
    b = (await client.post("/api/v1/students", json=admit_body(pg, await photo(client), name="Sara", b_form="17301-1234567-2"))).json()
    assert b["student_sign_in"]["username"] == "2026-002"


async def test_who_may(client, school, make_user):
    pg_main, pg_girls = school["places"][("Main", "Playgroup")], school["places"][("Girls", "Playgroup")]
    a = (await client.post("/api/v1/students", json=admit_body(pg_girls, await photo(client)))).json()
    await client.post("/api/v1/auth/logout")

    from app.auth.models import UserRole
    from app.core.db import SessionLocal

    head = await make_user(username="EMP-0009", roles=("TEACHER",))
    async with SessionLocal() as db:
        db.add(UserRole(user_id=head.id, role="CAMPUS_HEAD", campus_id=__import__("uuid").UUID(school["main"])))
        await db.commit()
    await sign_in(client, "EMP-0009")
    opts = (await client.get("/api/v1/students/options")).json()
    assert {s["campus"] for s in opts["sections"]} == {"Main"} and [c["name"] for c in opts["campuses"]] == ["Main"]
    assert (await client.get(f"/api/v1/students/{a['id']}")).status_code == 404        # the girls campus is not theirs
    assert (await client.get("/api/v1/students")).json()["total"] == 0
    p = await photo(client)
    r = await client.post("/api/v1/students", json=admit_body(pg_girls, p, name="Xavier", b_form="17301-1234567-5"))
    assert r.status_code == 403, r.text
    assert (await client.post("/api/v1/students", json=admit_body(pg_main, p, name="Xavier", b_form="17301-1234567-5"))).status_code == 201
    await client.post("/api/v1/auth/logout")

    await make_user(username="EMP-0002", roles=("ACCOUNTS",))
    await sign_in(client, "EMP-0002")
    assert (await client.get("/api/v1/students")).json()["total"] == 2               # accounts: every campus
    await client.post("/api/v1/auth/logout")
    await make_user(username="EMP-0003", roles=("TEACHER",))
    await sign_in(client, "EMP-0003")
    assert (await client.get("/api/v1/students")).status_code == 403
    assert "not part of your role" in (await client.get("/students")).text
