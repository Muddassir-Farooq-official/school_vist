"""BISE / FBISE board results for classes 9 to 12 (3.3.0): 33% per subject, grades, the summary, hand entry and the CSV."""
from __future__ import annotations

import pytest

from app.school.board import compute, grade_of
from tests.integration.test_fees import _create_and_activate_student, _login_admin

pytestmark = pytest.mark.asyncio


def test_pass_mark_grades_and_absent():
    ok = compute([{"name": "English", "obtained": 60, "max": 75}, {"name": "Maths", "obtained": 25, "max": 75}])
    assert ok["status"] == "PASS" and ok["total_obtained"] == 85 and ok["total_max"] == 150 and ok["grade"] == grade_of(ok["percentage"])
    fail = compute([{"name": "English", "obtained": 70, "max": 75}, {"name": "Maths", "obtained": 24, "max": 75}])   # 24/75 = 32%
    assert fail["status"] == "FAIL" and fail["grade"] == ""
    assert compute([{"name": "English", "obtained": None, "max": 75}])["status"] == "ABSENT"
    assert compute([{"name": "A", "obtained": 70, "max": 75}, {"name": "B", "obtained": None, "max": 75}])["status"] == "FAIL"
    assert [grade_of(p) for p in (80, 79.9, 70, 60, 50, 40, 33, 32.9)] == ["A+", "A", "A", "B", "C", "D", "E", "F"]


async def _two(client):
    a, _ = await _create_and_activate_student(client, cnic="79301-0000001-1")
    b, _ = await _create_and_activate_student(client, cnic="79301-0000002-1")
    await _login_admin(client)
    ra = (await client.get(f"/api/v1/students/{a}")).json()["roll_number"]
    rb = (await client.get(f"/api/v1/students/{b}")).json()["roll_number"]
    return a, ra, b, rb


async def test_hand_entry_correction_summary_and_removal(app_client, admin_user):
    a, ra, b, rb = await _two(app_client)
    body = {"student_id": a, "exam": "SSC2", "year": 2026, "board": "BISE Abbottabad", "board_roll_no": "412233",
            "subjects": [{"name": "English", "obtained": 70, "max": 75}, {"name": "Mathematics", "obtained": 70, "max": 75}]}
    r = await app_client.put("/api/v1/school/board-results", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "PASS" and r.json()["grade"] == "A+"
    body["subjects"][1]["obtained"] = 20                                        # corrected: Mathematics 20/75 is below 33%
    assert (await app_client.put("/api/v1/school/board-results", json=body)).json()["status"] == "FAIL"
    await app_client.put("/api/v1/school/board-results", json={**body, "student_id": b, "subjects": [{"name": "English", "obtained": 50, "max": 75},
                                                                                                    {"name": "Mathematics", "obtained": 40, "max": 75}]})
    out = (await app_client.get("/api/v1/school/board-results", params={"exam": "SSC2", "year": 2026})).json()
    s = out["summary"]
    assert len(out["items"]) == 2 and s["appeared"] == 2 and s["passed"] == 1 and s["pass_pct"] == 50.0
    maths = next(x for x in s["subjects"] if x["name"] == "Mathematics")
    assert maths["appeared"] == 2 and maths["passed"] == 1
    assert s["top"][0]["roll_no"] == rb
    mine = (await app_client.get(f"/api/v1/school/board-results/students/{a}")).json()
    assert len(mine) == 1 and mine[0]["exam_label"] == "SSC Part II"
    assert (await app_client.delete(f"/api/v1/school/board-results/{mine[0]['id']}")).status_code == 204
    assert (await app_client.get(f"/api/v1/school/board-results/students/{a}")).json() == []
    bad = await app_client.put("/api/v1/school/board-results", json={**body, "subjects": [{"name": "English", "obtained": 80, "max": 75}]})
    assert bad.status_code == 422


async def test_csv_is_checked_first_and_saved_all_or_nothing(app_client, admin_user):
    a, ra, b, rb = await _two(app_client)
    good = (f"roll_no,board_roll_no,subject,obtained,max\n{ra},5001,English,60,75\n{ra},5001,Physics,ABS,75\n"
            f"{rb},5002,English,65,75\n{rb},5002,Physics,55,75\n").encode()
    form = {"exam": "HSSC1", "year": "2026", "board": "FBISE"}
    chk = await app_client.post("/api/v1/school/board-results/upload", data={**form, "save": "false"}, files={"file": ("r.csv", good, "text/csv")})
    assert chk.status_code == 200, chk.text
    c = chk.json()
    assert c["rows"] == 4 and c["students"] == 2 and c["errors"] == [] and c["saved"] == 0
    assert {p["roll_no"]: p["status"] for p in c["preview"]} == {ra: "FAIL", rb: "PASS"}       # absent from Physics fails it
    from app.school.board import BoardResultsService

    rows = [{"status": p["status"], "percentage": p["percentage"], "subjects": [{"name": "Physics", "obtained": None, "max": 75, "passed": False}]}
            for p in c["preview"] if p["roll_no"] == ra]
    phys = BoardResultsService.summary(rows)["subjects"][0]
    assert phys["appeared"] == 1 and phys["passed"] == 0 and phys["absent"] == 1 and phys["pass_pct"] == 0.0
    assert (await app_client.get("/api/v1/school/board-results", params={"exam": "HSSC1", "year": 2026})).json()["items"] == []

    wrong = good + b"99999,1,English,50,75\n" + f"{rb},5002,Chemistry,90,75\n".encode()
    w = await app_client.post("/api/v1/school/board-results/upload", data={**form, "save": "true"}, files={"file": ("r.csv", wrong, "text/csv")})
    assert w.status_code == 422 and len(w.json()["error"]["details"]["errors"]) == 2
    assert (await app_client.get("/api/v1/school/board-results", params={"exam": "HSSC1", "year": 2026})).json()["items"] == []   # nothing saved

    ok = await app_client.post("/api/v1/school/board-results/upload", data={**form, "save": "true"}, files={"file": ("r.csv", good, "text/csv")})
    assert ok.status_code == 200 and ok.json()["saved"] == 2
    items = (await app_client.get("/api/v1/school/board-results", params={"exam": "HSSC1", "year": 2026})).json()["items"]
    assert {i["roll_no"]: (i["board"], i["board_roll_no"], i["source"]) for i in items} == {ra: ("FBISE", "5001", "CSV"), rb: ("FBISE", "5002", "CSV")}
    missing = await app_client.post("/api/v1/school/board-results/upload", data={**form, "save": "false"},
                                    files={"file": ("r.csv", b"name,marks\nx,1\n", "text/csv")})
    assert missing.status_code == 422 and "roll_no" in missing.json()["error"]["message"]


async def test_page_and_permission(app_client, admin_user):
    await _login_admin(app_client)
    page = await app_client.get("/dashboard/admin/board-results")
    assert page.status_code == 200 and "Board results" in page.text and "board-results.js" in page.text
    app_client.cookies.clear()
    assert (await app_client.get("/api/v1/school/board-results/rules")).status_code == 401
