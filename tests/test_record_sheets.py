"""The student and employee records as vist_lms's sheets (11.3): Profile %, results on the record, and the record inside the list's dialog."""
from __future__ import annotations

from tests.conftest import sign_in
from tests.school_fixtures import admit_body, photo, school  # noqa: F401  (the fixture)


async def test_student_profile_percent_and_the_sheet_page(client, school):  # noqa: F811
    a = (await client.post("/api/v1/students", json=admit_body(school["places"][("A", "Playgroup")], await photo(client)))).json()
    row = next(x for x in (await client.get("/api/v1/students")).json()["items"] if x["id"] == a["id"])
    p = row["profile"]
    assert 0 < p["percent"] <= 100 and p["total"] == 13 and p["done"] == 13 - len(p["missing"]) and "Photo" not in p["missing"]
    one = (await client.get(f"/api/v1/students/{a['id']}")).json()
    assert one["profile"] == p
    assert (await client.get(f"/api/v1/students/{a['id']}/results")).json() == {"items": []}
    # the full page has the menu; inside the list's dialog (?embed=1) it is the sheet alone
    full = (await client.get(f"/students/{a['id']}", headers={"Accept": "text/html"})).text
    sheet = (await client.get(f"/students/{a['id']}?embed=1", headers={"Accept": "text/html"})).text
    assert 'class="drawer-section' in full and 'class="drawer-section' not in sheet and "sf-embed" in sheet and 'id="sf-tabs"' in sheet
    assert 'class="sf-embed-head"' in (await client.get("/students/new?embed=1", headers={"Accept": "text/html"})).text
    lst = (await client.get("/students", headers={"Accept": "text/html"})).text
    assert 'id="student-sheet"' in lst and "sheet_dialog.js" in lst
    # the dialog shows this site's own pages only
    r = await client.get("/students")
    assert "frame-ancestors 'self'" in r.headers["content-security-policy"] and r.headers["x-frame-options"] == "SAMEORIGIN"


async def test_employee_profile_percent_and_sheet(client, school):  # noqa: F811
    nadia = (await client.post("/api/v1/staff", json={"full_name": "Nadia Hussain", "roles": ["TEACHER"], "mobile": "03001234567"})).json()
    row = next(x for x in (await client.get("/api/v1/staff")).json()["items"] if x["id"] == nadia["id"])
    assert row["profile"]["percent"] == 25 and set(row["profile"]["missing"]) == {"Designation", "CNIC", "Gender", "Joined on", "Qualification", "Address"}
    await client.put(f"/api/v1/staff/{nadia['id']}", json={"full_name": "Nadia Hussain", "roles": ["TEACHER"], "mobile": "03001234567", "designation": "Teacher",
                                                         "cnic": "35202-1234567-1", "gender": "F", "joined_on": "2025-08-01", "qualification": "B.Ed.", "address": "Lahore"})
    assert (await client.get(f"/api/v1/staff/{nadia['id']}")).json()["profile"]["percent"] == 100
    sheet = (await client.get(f"/staff/{nadia['id']}?embed=1", headers={"Accept": "text/html"})).text
    assert 'id="sp-tabs"' in sheet and "Pay &amp; advances" in sheet and "Job, status &amp; access" in sheet and 'class="drawer-section' not in sheet
    assert 'id="student-sheet"' in (await client.get("/staff", headers={"Accept": "text/html"})).text


async def test_results_on_the_record_are_for_the_office(client, school, make_user):  # noqa: F811
    a = (await client.post("/api/v1/students", json=admit_body(school["places"][("A", "Playgroup")], await photo(client)))).json()
    await make_user(username="EMP-0009", roles=("TEACHER",))
    await sign_in(client, "EMP-0009")
    assert (await client.get(f"/api/v1/students/{a['id']}/results")).status_code == 403
