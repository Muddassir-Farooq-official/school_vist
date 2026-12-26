"""Uploading existing students from a spreadsheet (Phase 1c)."""
from __future__ import annotations

import csv
import io

from tests.school_fixtures import admit_body, photo

HEAD = ["Admission no.", "Full name", "Gender (M/F)", "Date of birth", "B-Form", "Father's name", "Father's / guardian's CNIC", "Mobile",
        "Campus", "Class", "Group", "Section", "Roll no."]


def xlsx(rows, head=HEAD) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Students"
    ws.append(head)
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def csv_bytes(rows, head=HEAD) -> bytes:
    s = io.StringIO()
    w = csv.writer(s)
    w.writerow(head)
    w.writerows(rows)
    return s.getvalue().encode("utf-8-sig")


GOOD = [["1456", "Ali Raza", "M", "04/05/2018", "17301-1111111-1", "Raza Khan", "17301-9999999-1", "0300-1110001", "Main", "Class 1", "", "A", ""],
        ["1457", "Sara Raza", "F", "2020-01-09", "1730122222221", "Raza Khan", "17301-9999999-1", "03001110001", "Main", "Playgroup", "", "A", ""],
        ["GVS/2019/22", "Hamza Ali", "M", "11/11/2011", "17301-3333333-1", "Ali Shah", "17301-8888888-1", "0311-2223334", "Girls", "Class 9", "Science", "A", "5"]]


async def send(client, data: bytes, name="students.xlsx", check=True):
    return await client.post("/api/v1/students/upload", files={"file": (name, data)}, data={"check": "true" if check else "false"})


async def test_template_downloads(client, school):
    r = await client.get("/api/v1/students/upload/template?format=xlsx")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.openxmlformats")
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(r.content))
    assert wb["Students"]["A1"].value == "Admission no." and "How to fill" in wb.sheetnames
    c = await client.get("/api/v1/students/upload/template?format=csv")
    assert c.text.lstrip("\ufeff").startswith("Admission no.,Full name")


async def test_check_then_save_with_families_and_sign_ins(client, school):
    r = await send(client, xlsx(GOOD))
    b = r.json()
    assert r.status_code == 200 and b["saved"] is False and b["good"] == 3 and b["problems"] == [] and b["new_families"] == 2
    assert (await client.get("/api/v1/students")).json()["total"] == 0                  # checking saves nothing
    b = (await send(client, xlsx(GOOD), check=False)).json()
    assert b["saved"] is True and b["good"] == 3
    assert sorted(x["username"] for x in b["logins"]) == ["03001110001", "03112223334"]   # one per family
    assert all(x["password"] for x in b["logins"])
    lst = (await client.get("/api/v1/students")).json()
    assert lst["total"] == 3 and {s["admission_no"] for s in lst["items"]} == {"1456", "1457", "GVS/2019/22"}
    assert (await client.get("/api/v1/students?no_photo=true")).json()["total"] == 3
    ali = next(s for s in lst["items"] if s["admission_no"] == "1456")
    got = (await client.get(f"/api/v1/students/{ali['id']}")).json()
    assert [c["admission_no"] for c in got["family"]["children"]] == ["1456", "1457"] and got["b_form"] == "17301-1111111-1"
    assert next(s for s in lst["items"] if s["admission_no"] == "GVS/2019/22")["roll_no"] == 5
    # an uploaded student without a photo can still be changed
    body = {"student": {**{k: got[k] for k in ("full_name", "gender", "date_of_birth", "b_form", "religion", "nationality", "blood_group",
                                              "medical_notes", "previous_school", "previous_class", "previous_result")}, "photo": "", "blood_group": "O+"},
            "family": {k: got["family"][k] for k in ("guardian_cnic", "father_name", "guardian_relation", "guardian_name", "mother_name", "mother_cnic",
                                                    "mobile", "mobile2", "address")}, "section_id": got["section_id"]}
    assert (await client.put(f"/api/v1/students/{ali['id']}", json=body)).status_code == 200
    audit = (await client.get("/api/v1/audit?action=students.upload")).json()["items"][0]["summary"]
    assert "Uploaded 3 students" in audit and "2 new families" in audit


async def test_wrong_rows_save_nothing(client, school):
    p = await photo(client)
    await client.post("/api/v1/students", json=admit_body(school["places"][("Main", "Class 1")], p, b_form="17301-5555555-1", previous_school="X School"))
    rows = [GOOD[0],
            ["1456", "Copy", "M", "04/05/2018", "17301-1111112-1", "Raza Khan", "17301-9999999-1", "03001110001", "Main", "Class 1", "", "A", ""],
            ["1500", "Has B-Form", "M", "04/05/2018", "17301-5555555-1", "X", "17301-7777777-1", "03001110005", "Main", "Class 1", "", "A", ""],
            ["1501", "No Section", "F", "31/02/2018", "123", "Y", "", "12345", "Main", "Class 7", "", "C", ""],
            ["1502", "Other Father", "M", "01/01/2015", "17301-6666666-1", "Someone Else", "17301-9999999-1", "03001110001", "Main", "Class 1", "", "A", ""]]
    b = (await send(client, csv_bytes(rows), name="s.csv", check=False)).json()
    assert b["saved"] is False and b["good"] == 1
    probs = {p["row"]: " | ".join(p["problems"]) for p in b["problems"]}
    assert "also on row 2" in probs[3]
    assert "already student 2026-001" in probs[4]
    assert "not a date" in probs[5] and "13 digits" in probs[5] and "CNIC" in probs[5] and "mobile" in probs[5] and "no section Class 7" in probs[5]
    assert "another father's name" in probs[6]
    assert (await client.get("/api/v1/students")).json()["total"] == 1                  # only the one admitted before
    bad_head = await send(client, csv_bytes([["x"]], head=["Name"]), name="s.csv")
    assert bad_head.status_code == 422 and "columns are missing" in bad_head.json()["error"]["message"]
    assert (await send(client, b"hello", name="s.pdf")).status_code == 422


async def test_new_numbers_pass_over_old_ones(client, school):
    rows = [["2026-001", "Old Number", "M", "04/05/2018", "17301-1111111-1", "Raza Khan", "17301-9999999-1", "0300-1110001", "Main", "Class 1", "", "A", ""]]
    assert (await send(client, xlsx(rows), check=False)).json()["saved"] is True
    r = await client.post("/api/v1/students", json=admit_body(school["places"][("Main", "Class 1")], await photo(client), b_form="17301-5555555-1",
                                                              cnic="17301-1212121-1", mobile="0300-5550000", previous_school="X School"))
    assert r.json()["admission_no"] == "2026-002" and r.json()["roll_no"] == 2


async def test_campus_heads_upload_only_their_campus(client, school, make_user):
    import uuid

    from app.auth.models import UserRole
    from app.core.db import SessionLocal
    from tests.conftest import sign_in

    await client.post("/api/v1/auth/logout")
    head = await make_user(username="EMP-0009", roles=("TEACHER",))
    async with SessionLocal() as db:
        db.add(UserRole(user_id=head.id, role="CAMPUS_HEAD", campus_id=uuid.UUID(school["main"])))
        await db.commit()
    await sign_in(client, "EMP-0009")
    b = (await send(client, xlsx(GOOD))).json()
    assert [p["row"] for p in b["problems"]] == [4] and "not a campus you look after" in b["problems"][0]["problems"][0]
