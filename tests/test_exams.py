"""Exams and report cards (Phase 4): papers from subjects, who enters marks, results with grades and positions, publishing."""
from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import update

from tests.conftest import sign_in
from tests.test_fees import _admit


@pytest.fixture(autouse=True)
def _day(monkeypatch):
    import app.students.router as sr
    monkeypatch.setattr(sr, "today", lambda: date(2026, 12, 14))


async def _school(client, school, make_user):
    cls = school["classes"]["Playgroup"]["id"]
    subs = {}
    for name, total, passing in (("English", 50, 17), ("Urdu", 50, 17), ("Mathematics", 100, 33)):
        subs[name] = (await client.post(f"/api/v1/setup/classes/{cls}/subjects", json={"name": name, "total_marks": total, "pass_marks": passing})).json()["id"]
    pg = school["places"][("Main", "Playgroup")]
    kids = [await _admit(client, pg, name=n, b_form=f"17301-123456{i}-{i}", cnic=f"17301-765432{i}-{i}", mobile=f"0300-111222{i}", dob="2020-01-0" + str(i + 1))
            for i, n in enumerate(("Ali Raza", "Sara Khan", "Omar Shah", "Zoya Ali"))]
    t = await make_user(username="EMP-0003", roles=("TEACHER",), name="Nadia Hussain")
    teachers = (await client.get(f"/api/v1/teaching?section_id={pg}")).json()["teachers"]
    assert (await client.put("/api/v1/teaching", json={"section_id": pg, "subject_id": subs["Mathematics"], "teacher_id": teachers[0]["id"]})).status_code == 200
    e = (await client.post("/api/v1/exams", json={"name": "First term", "starts_on": "2026-10-01", "ends_on": "2026-10-10", "class_ids": [cls]})).json()
    assert e["papers"] == 3
    return cls, subs, pg, kids, e["id"], t


async def test_marks_results_grades_and_positions(client, school, make_user):
    cls, subs, pg, kids, exam, _ = await _school(client, school, make_user)
    d = (await client.get(f"/api/v1/exams/{exam}")).json()
    papers = {p["subject"]: p["id"] for p in d["by_class"][0]["papers"]}
    assert {(s["label"], s["campus"]): s["students"] for s in d["by_class"][0]["sections"]}[("Playgroup - A", "Main")] == 4, d["by_class"][0]["sections"]
    # a short English paper out of 40 this term
    assert (await client.put(f"/api/v1/exams/papers/{papers['English']}", json={"total_marks": 40, "pass_marks": 14})).status_code == 200
    await client.put(f"/api/v1/exams/{exam}", json={"state": "MARKING"})
    ali, sara, omar, zoya = (k["id"] for k in kids)
    marks = {"English": {ali: 36, sara: 30, omar: 30, zoya: 10}, "Urdu": {ali: 45, sara: 40, omar: 40, zoya: 30}, "Mathematics": {ali: 90, sara: 60, omar: 60, zoya: 80}}
    for sub, m in marks.items():
        r = await client.put(f"/api/v1/exams/papers/{papers[sub]}/sections/{pg}", json={"marks": {k: {"marks": v} for k, v in m.items()}})
        assert r.json()["saved"] == 4
    assert (await client.put(f"/api/v1/exams/papers/{papers['English']}/sections/{pg}", json={"marks": {ali: {"marks": 41}}})).status_code == 422
    res = (await client.get(f"/api/v1/exams/{exam}/results?section_id={pg}")).json()
    by = {r["name"]: r for r in res["rows"]}
    assert by["Ali Raza"]["percent"] == round(171 * 100 / 190, 2) and by["Ali Raza"]["grade"] == "A+" and by["Ali Raza"]["position"] == 1
    assert by["Sara Khan"]["position"] == 2 and by["Omar Shah"]["position"] == 2            # equal % share the position
    assert by["Zoya Ali"]["passed"] is False and by["Zoya Ali"]["position"] is None and by["Zoya Ali"]["result"] == "Fail"   # English below its pass marks
    eng = next(c for c in by["Zoya Ali"]["cells"] if c["subject"] == "English")
    assert eng["passed"] is False and eng["grade"] == "F"
    # the paper's total cannot go below marks already given
    assert (await client.put(f"/api/v1/exams/papers/{papers['English']}", json={"total_marks": 30, "pass_marks": 10})).status_code == 422


async def test_who_enters_marks_and_who_sees_results(client, school, make_user):
    cls, subs, pg, kids, exam, _ = await _school(client, school, make_user)
    papers = {p["subject"]: p["id"] for p in (await client.get(f"/api/v1/exams/{exam}")).json()["by_class"][0]["papers"]}
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "EMP-0003")
    assert (await client.get("/api/v1/exams")).json()["exams"] == []                                  # still being set up: not shown to teachers
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "admin")
    await client.put(f"/api/v1/exams/{exam}", json={"state": "MARKING"})
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "EMP-0003")
    mine = (await client.get(f"/api/v1/exams/{exam}/to-mark")).json()
    assert [p["subject"] for p in mine["papers"]] == ["Mathematics"]                                   # her subject only
    assert (await client.put(f"/api/v1/exams/papers/{papers['Mathematics']}/sections/{pg}", json={"marks": {kids[0]["id"]: {"marks": 70}}})).status_code == 200
    assert (await client.put(f"/api/v1/exams/papers/{papers['Urdu']}/sections/{pg}", json={"marks": {kids[0]["id"]: {"marks": 30}}})).status_code == 404
    assert (await client.get(f"/api/v1/exams/{exam}/results?section_id={pg}")).status_code == 200    # she teaches the section
    # the parent sees the report card only once the results are out
    from app.auth.models import User
    from app.core.db import SessionLocal
    from app.core.security import hash_password
    async with SessionLocal() as s:
        await s.execute(update(User).where(User.username == "03001112220").values(password_hash=hash_password("Start#2026x"), must_change_password=False))
        await s.commit()
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "03001112220")
    assert (await client.get(f"/api/v1/exams/{exam}/report/{kids[0]['id']}")).status_code == 404
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "admin")
    r = (await client.put(f"/api/v1/exams/{exam}", json={"state": "PUBLISHED"})).json()
    assert r["told"] == 1
    assert (await client.put(f"/api/v1/exams/papers/{papers['Urdu']}/sections/{pg}", json={"marks": {kids[0]["id"]: {"marks": 30}}})).status_code == 422
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "03001112220")
    card = (await client.get(f"/api/v1/exams/{exam}/report/{kids[0]['id']}")).json()
    assert card["student"]["name"] == "Ali Raza" and card["exam"]["name"] == "First term" and card["result"]["result"] == "Incomplete"
    assert (await client.get(f"/api/v1/exams/{exam}/report/{kids[1]['id']}")).status_code == 404     # another family's child
    assert (await client.get("/api/v1/exams-mine")).json()["children"][0]["results"][0]["exam"] == "First term"
    assert any("First term results are out" == n["title"] for n in (await client.get("/api/v1/messages")).json()["items"])


async def test_grade_scale(client, school, make_user):
    s = (await client.get("/api/v1/exam-scale")).json()
    assert [r["grade"] for r in s["scale"]] == ["A+", "A", "B", "C", "D", "E", "F"]
    assert (await client.put("/api/v1/exam-scale", json={"scale": [{"min": 90, "grade": "A"}, {"min": 10, "grade": "F"}]})).status_code == 422
    r = await client.put("/api/v1/exam-scale", json={"scale": [{"min": 0, "grade": "F"}, {"min": 50, "grade": "P"}, {"min": 85, "grade": "D"}]})
    assert [x["grade"] for x in r.json()["scale"]] == ["D", "P", "F"]
