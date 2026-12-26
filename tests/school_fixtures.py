"""Shared by the student, admission and upload tests: a small school and helpers to admit into it."""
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
