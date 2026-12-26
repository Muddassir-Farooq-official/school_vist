"""Admissions (Phase 1b): inquiry -> form -> test -> admitted, examiners, the 33% rule, the Class 11 merit list."""
from __future__ import annotations

import uuid

import pytest

from tests.conftest import sign_in
from tests.test_students import admit_body, jpeg, photo, school  # noqa: F401 - fixtures and helpers shared with the students tests


@pytest.fixture
async def college(client, school):  # noqa: F811
    """The school, plus First Year (Class 11, merit list) with its groups and a Pre-Medical section at Main."""
    r = await client.post("/api/v1/setup/classes", json={"name": "First Year", "stage": "HSSC1"})
    assert r.status_code == 201, r.text
    setup = (await client.get("/api/v1/setup")).json()
    fy = next(c for c in setup["classes"] if c["name"] == "First Year")
    groups = {g["name"]: g["id"] for g in fy["groups"]}
    sess = setup["sections_session_id"]
    for g in ("Pre-Medical", "ICS"):
        await client.put("/api/v1/setup/sections", json={"session_id": sess, "campus_id": school["main"], "class_id": fy["id"], "group_id": groups[g], "count": 1})
    opts = (await client.get("/api/v1/admissions/options")).json()
    sections = {(s["campus"], s["class"], s["group"]): s["id"] for s in opts["sections"]}
    return {**school, "session": sess, "fy": fy["id"], "groups": groups, "sections": sections}


def inquiry(c, cls, *, name="Usman Ali", mobile="0333-1234567", group=None, campus=None, **kw):
    return {"session_id": c["session"], "class_id": cls, "group_id": group, "campus_id": campus or c["main"], "full_name": name, "mobile": mobile, **kw}


async def complete_form(client, c, cls, n: int, **kw) -> str:
    body = inquiry(c, cls, name=kw.pop("name", f"Applicant {n:02d}"), mobile=f"03331234{n:03d}", **kw)
    a = (await client.post("/api/v1/admissions/applicants", json=body)).json()
    full = {**body, "gender": "M", "date_of_birth": kw.get("dob", "2010-01-01"), "b_form": f"61101-{1000000 + n:07d}-1", "photo": await photo(client),
            "guardian_cnic": f"61101-{2000000 + n:07d}-1", "father_name": f"Father {n:02d}", "previous_school": "City School"}
    full.pop("dob", None)
    r = await client.put(f"/api/v1/admissions/applicants/{a['id']}", json=full)
    assert r.status_code == 200, r.text
    r = await client.post(f"/api/v1/admissions/applicants/{a['id']}/complete")
    assert r.status_code == 200, r.text
    return a["id"]


async def test_inquiry_to_admitted_without_a_test(client, college):
    c1 = college["classes"]["Class 1"]["id"]
    a = (await client.post("/api/v1/admissions/applicants", json=inquiry(college, c1, how_heard="A neighbour"))).json()
    assert a["application_no"] == "APP-2026-0001"
    r = await client.post(f"/api/v1/admissions/applicants/{a['id']}/complete")
    assert r.status_code == 422 and "photo" in r.json()["error"]["details"]["missing"] and "previous school" in r.json()["error"]["details"]["missing"]
    assert (await client.post(f"/api/v1/admissions/applicants/{a['id']}/admit", json={"section_id": college["places"][("Main", "Class 1")]})).status_code == 422
    aid = await complete_form(client, college, c1, 2)
    got = (await client.get(f"/api/v1/admissions/applicants/{aid}")).json()
    assert got["step"] == "FORM" and got["missing"] == [] and got["result"]["can_admit"] is True
    r = await client.post(f"/api/v1/admissions/applicants/{aid}/admit", json={"section_id": college["places"][("Main", "Class 1")]})
    assert r.status_code == 200, r.text
    assert r.json()["admission_no"] == "2026-001" and r.json()["parent_sign_in"]["username"] == "03331234002"
    assert (await client.get(f"/api/v1/admissions/applicants/{aid}")).json()["step"] == "ADMITTED"
    st = (await client.get(f"/api/v1/students/{r.json()['id']}")).json()
    assert st["previous_school"] == "City School" and st["family"]["father_name"] == "Father 02"
    audit = (await client.get("/api/v1/audit?action=students.admit")).json()["items"][0]["summary"]
    assert "from application APP-2026-0002" in audit


async def test_test_marks_examiners_and_the_33_percent_rule(client, college, make_user):
    c1 = college["classes"]["Class 1"]["id"]
    teacher = await make_user(username="EMP-0003", roles=("TEACHER",), name="Nadia Hussain")
    await make_user(username="EMP-0004", roles=("TEACHER",), name="Other Teacher")
    r = await client.put("/api/v1/admissions/settings/classes", json={"session_id": college["session"], "class_id": c1, "test_total": 50,
                                                                    "test_when": "Sat 4 Apr, 9 AM", "test_place": "Hall", "examiner_ids": [str(teacher.id)]})
    assert r.status_code == 200, r.text
    low, high = await complete_form(client, college, c1, 1), await complete_form(client, college, c1, 2)
    assert (await client.get(f"/api/v1/admissions/applicants/{low}")).json()["result"]["waiting_for"] == ["entry test marks"]
    await client.post("/api/v1/auth/logout")

    await sign_in(client, "EMP-0004")                                       # not an examiner for Class 1
    assert (await client.get("/api/v1/admissions/marking")).json()["items"] == []
    assert (await client.put(f"/api/v1/admissions/applicants/{low}/marks", json={"test_marks": 10})).status_code == 403
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "EMP-0003")
    assert len((await client.get("/api/v1/admissions/marking")).json()["items"]) == 2
    assert (await client.put(f"/api/v1/admissions/applicants/{low}/marks", json={"test_marks": 60})).status_code == 422     # out of 50
    assert (await client.put(f"/api/v1/admissions/applicants/{low}/marks", json={"test_marks": 16})).json()["step"] == "TESTED"   # 32%
    assert (await client.put(f"/api/v1/admissions/applicants/{high}/marks", json={"test_marks": 16.5})).json()["step"] == "TESTED"  # 33%
    assert (await client.get(f"/api/v1/admissions/applicants/{low}")).status_code == 403                   # teachers see marks only
    await client.post("/api/v1/auth/logout")

    await sign_in(client, "admin")
    bad = await client.post(f"/api/v1/admissions/applicants/{low}/admit", json={"section_id": college["places"][("Main", "Class 1")]})
    assert bad.status_code == 422 and "below 33%" in bad.json()["error"]["message"]
    ok = await client.post(f"/api/v1/admissions/applicants/{high}/admit", json={"section_id": college["places"][("Main", "Class 1")]})
    assert ok.status_code == 200
    assert (await client.post(f"/api/v1/admissions/applicants/{low}/close", json={"reason": "Failed the entry test"})).status_code == 200
    assert (await client.post(f"/api/v1/admissions/applicants/{low}/reopen")).json()["step"] == "TESTED"


async def test_class_11_merit_list(client, college):
    fy, pm = college["fy"], college["groups"]["Pre-Medical"]
    assert (await client.put("/api/v1/admissions/settings/classes", json={"session_id": college["session"], "class_id": fy, "test_total": 100})).status_code == 422
    await client.put("/api/v1/admissions/settings/classes", json={"session_id": college["session"], "class_id": fy, "test_total": 100, "interview_total": 20})
    await client.put("/api/v1/admissions/settings/seats", json={"session_id": college["session"], "campus_id": college["main"], "group_id": pm, "seats": 2})
    # (matric, test, interview, date of birth): scores 50*m/1100 + 30*t/100 + 20*i/20
    people = {"A": (990, 80, 15, "2010-03-01"),           # 45 + 24 + 15 = 84
              "B": (880, 90, 18, "2010-05-01"),           # 40 + 27 + 18 = 85
              "C": (1045, 70, 13, "2010-01-01"),          # 47.5 + 21 + 13 = 81.5
              "D": (935, 70, 17, "2010-02-01"),           # 42.5 + 21 + 17 = 80.5
              "E": (1000, 20, 20, "2010-02-01")}          # test 20% < 33%: not ranked
    ids = {}
    for n, (k, (m, t, i, dob)) in enumerate(people.items(), 1):
        aid = await complete_form(client, college, fy, n, name=f"Candidate {k}", group=pm, matric_obtained=m, matric_total=1100, dob=dob)
        assert (await client.put(f"/api/v1/admissions/applicants/{aid}/marks", json={"test_marks": t, "interview_marks": i})).json()["step"] == "TESTED"
        ids[k] = aid
    q = f"/api/v1/admissions/merit?session_id={college['session']}&campus_id={college['main']}&group_id={pm}"
    m = (await client.get(q)).json()
    assert [(r["full_name"][-1], r["rank"], r["within_seats"]) for r in m["ranked"]] == [("B", 1, True), ("A", 2, True), ("C", 3, False), ("D", 4, False)]
    assert m["ranked"][0]["merit_score"] == 85.0 and m["not_ranked"][0]["why"] == "entry test below 33%"
    # A does not come: closed, and C moves within the seats
    await client.post(f"/api/v1/admissions/applicants/{ids['A']}/close", json={"reason": "Did not come"})
    m = (await client.get(q)).json()
    assert [(r["full_name"][-1], r["within_seats"]) for r in m["ranked"]] == [("B", True), ("C", True), ("D", False)]
    sec = college["sections"][("Main", "First Year", "Pre-Medical")]
    assert (await client.post(f"/api/v1/admissions/applicants/{ids['B']}/admit", json={"section_id": college["sections"][("Main", "First Year", "ICS")]})).status_code == 422
    assert (await client.post(f"/api/v1/admissions/applicants/{ids['B']}/admit", json={"section_id": sec})).status_code == 200
    assert (await client.get(q)).json()["admitted"] == 1


async def test_a_tie_goes_to_higher_matric_then_older(client, college):
    fy, pm = college["fy"], college["groups"]["Pre-Medical"]
    await client.put("/api/v1/admissions/settings/classes", json={"session_id": college["session"], "class_id": fy, "test_total": 100, "interview_total": 20})
    # same score 80: X has more Matric marks; Y and Z the same, Z is older
    for n, (k, m, t, i, dob) in enumerate((("Y", 880, 80, 16, "2010-06-01"), ("X", 990, 75, 12.5, "2010-06-01"), ("Z", 880, 80, 16, "2009-12-01")), 1):
        aid = await complete_form(client, college, fy, n, name=f"Candidate {k}", group=pm, matric_obtained=m, matric_total=1100, dob=dob)
        await client.put(f"/api/v1/admissions/applicants/{aid}/marks", json={"test_marks": t, "interview_marks": i})
    m = (await client.get(f"/api/v1/admissions/merit?session_id={college['session']}&campus_id={college['main']}&group_id={pm}")).json()
    assert [r["full_name"][-1] for r in m["ranked"]] == ["X", "Z", "Y"] and {r["merit_score"] for r in m["ranked"]} == {80.0}


async def test_own_student_and_the_next_session(client, college):
    # one of the school's own students (here in Class 9) applies to First Year
    own = (await client.post("/api/v1/students", json=admit_body(college["places"][("Main", "Class 9")], await photo(client),
                                                                 previous_school="City School"))).json()
    fy, pm = college["fy"], college["groups"]["Pre-Medical"]
    await client.put("/api/v1/admissions/settings/classes", json={"session_id": college["session"], "class_id": fy, "test_total": 100, "interview_total": 20})
    a = (await client.post("/api/v1/admissions/applicants", json=inquiry(college, fy, name="Ali Raza", mobile="0300-1112223", group=pm,
                                                                         existing_admission_no="2026-001", matric_obtained=900, matric_total=1100))).json()
    got = (await client.get(f"/api/v1/admissions/applicants/{a['id']}")).json()
    assert got["b_form"] == "17301-1234567-1" and got["father_name"] == "Raza Khan" and got["photo"] and got["missing"] == []
    await client.post(f"/api/v1/admissions/applicants/{a['id']}/complete")                       # their own B-Form is not a duplicate
    await client.put(f"/api/v1/admissions/applicants/{a['id']}/marks", json={"test_marks": 60, "interview_marks": 12})
    r = await client.post(f"/api/v1/admissions/applicants/{a['id']}/admit", json={"section_id": college["sections"][("Main", "First Year", "Pre-Medical")]})
    assert r.status_code == 200 and r.json()["existing"] is True and r.json()["admission_no"] == own["admission_no"]
    s = (await client.get(f"/api/v1/students/{own['id']}")).json()
    assert s["section"] == "First Year Pre-Medical - A" and s["roll_no"] == 1

    # the next session: set up, its sections, an applicant admitted into it
    nxt = (await client.post("/api/v1/setup/sessions", json={"starts_on": "2027-04-01", "ends_on": "2028-03-31"})).json()["id"]
    c1 = college["classes"]["Class 1"]["id"]
    await client.put("/api/v1/setup/sections", json={"session_id": nxt, "campus_id": college["main"], "class_id": c1, "group_id": None, "count": 1})
    opts = (await client.get("/api/v1/admissions/options")).json()
    assert [s["name"] for s in opts["sessions"]] == ["2026-27", "2027-28"]
    next_sec = next(s["id"] for s in opts["sections"] if s["session_id"] == nxt)
    aid = await complete_form(client, {**college, "session": nxt}, c1, 9)
    r = await client.post(f"/api/v1/admissions/applicants/{aid}/admit", json={"section_id": next_sec})
    assert r.status_code == 200 and r.json()["admission_no"] == "2027-001"                           # the next session's year
    # the ordinary admission form still places students in the current session only
    body = admit_body(next_sec, await photo(client), name="Late Comer", b_form="17301-1234567-8", previous_school="X School")
    assert (await client.post("/api/v1/students", json=body)).status_code == 422


async def test_who_may_set_up_and_see(client, college, make_user):
    await client.post("/api/v1/auth/logout")
    await make_user(username="EMP-0002", roles=("ACCOUNTS",))
    await sign_in(client, "EMP-0002")
    assert (await client.get("/api/v1/admissions/settings")).status_code == 403                     # settings: school admins
    a = (await client.post("/api/v1/admissions/applicants", json=inquiry(college, college["classes"]["Class 1"]["id"]))).json()
    assert a["application_no"].startswith("APP-2026-")                                              # accounts take inquiries
    assert (await client.put(f"/api/v1/admissions/applicants/{a['id']}/marks", json={"test_marks": 1})).status_code == 403   # but do not mark
    assert (await client.get("/admissions")).status_code == 200
    assert (await client.get(f"/api/v1/admissions/applicants/{uuid.uuid4()}")).status_code == 404
