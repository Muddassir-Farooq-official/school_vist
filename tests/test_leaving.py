"""Leaving, struck off, coming back, certificates and their QR check, the school's logo (Phase 1d)."""
from __future__ import annotations

from datetime import date

from tests.conftest import sign_in
from app.students.router import today as school_today  # the school's day (Pakistan), not the machine's (UTC in CI)
from tests.school_fixtures import admit_body, jpeg, photo


async def _admitted(client, school, **kw):
    r = await client.post("/api/v1/students", json=admit_body(school["places"][("A", "Class 1")], await photo(client), previous_school="City School", **kw))
    assert r.status_code == 201, r.text
    return r.json()


def test_dates_in_words():
    from app.students.leaving import date_in_words

    assert date_in_words(date(2017, 5, 4)) == "Fourth May, Two Thousand Seventeen"
    assert date_in_words(date(2009, 12, 21)) == "Twenty-First December, Two Thousand Nine"
    assert date_in_words(date(1999, 1, 30)) == "Thirtieth January, Nineteen Hundred Ninety-Nine"
    assert date_in_words(date(2000, 2, 12)) == "Twelfth February, Two Thousand"


async def test_leave_certificate_reprint_and_verify(client, school):
    a = await _admitted(client, school)
    sid = a["id"]
    # a character certificate can be given while studying; the SLC only after leaving
    cc = (await client.post(f"/api/v1/students/{sid}/certificates", json={"kind": "CC", "conduct": "Very good"})).json()
    assert cc["serial"] == "CC-2026-0001"
    r = await client.post(f"/api/v1/students/{sid}/certificates", json={"kind": "SLC", "conduct": "Good", "last_exam": "Annual 2026"})
    assert r.status_code == 422 and "has left" in r.json()["error"]["message"]
    today = school_today().isoformat()
    assert (await client.post(f"/api/v1/students/{sid}/leave", json={"status": "LEFT", "on": "2020-01-01", "reason": "Moving"})).status_code == 422
    r = await client.post(f"/api/v1/students/{sid}/leave", json={"status": "LEFT", "on": today, "reason": "Family moving to another city"})
    assert r.status_code == 200
    s = (await client.get(f"/api/v1/students/{sid}")).json()
    assert s["status"] == "LEFT" and s["leaving_reason"] == "Family moving to another city"
    assert (await client.get("/api/v1/students")).json()["total"] == 0                      # not on the "studying" list
    assert (await client.get("/api/v1/students?status=LEFT")).json()["total"] == 1
    no_exam = await client.post(f"/api/v1/students/{sid}/certificates", json={"kind": "SLC", "conduct": "Good"})
    assert no_exam.status_code == 422 and "last exam" in no_exam.json()["error"]["message"]
    slc = (await client.post(f"/api/v1/students/{sid}/certificates", json={"kind": "SLC", "conduct": "Good", "last_exam": "Annual 2026, Class 1, 81%"})).json()
    assert slc["serial"] == "SLC-2026-0001"
    again = await client.post(f"/api/v1/students/{sid}/certificates", json={"kind": "SLC", "conduct": "Good", "last_exam": "x"})
    assert again.status_code == 422 and "Duplicate" in again.json()["error"]["message"]

    c = (await client.get(f"/api/v1/certificates/{slc['id']}")).json()
    d = c["data"]
    assert d["name"] == "Ali Raza" and d["father_name"] == "Raza Khan" and d["admitted_class"] == "Class 1" and d["class_now"] == "Class 1"
    assert d["date_of_birth_words"] == "Fourth May, Two Thousand Nineteen" and d["conduct"] == "Good" and d["reason"] == "Family moving to another city"
    assert c["duplicate"] is False and c["qr_svg"].startswith("<svg") and "/verify/" in c["verify_url"]
    assert (await client.post(f"/api/v1/certificates/{slc['id']}/print")).json() == {"duplicate": False, "prints": 1}
    assert (await client.post(f"/api/v1/certificates/{slc['id']}/print")).json() == {"duplicate": True, "prints": 2}
    assert (await client.get(f"/api/v1/certificates/{slc['id']}")).json()["duplicate"] is True
    prints = (await client.get("/api/v1/audit?action=certificates.print")).json()
    assert prints["total"] == 2 and "(duplicate)" in prints["items"][0]["summary"]

    # the QR page, signed out
    code = c["verify_url"].rsplit("/", 1)[1]
    await client.post("/api/v1/auth/logout")
    v = (await client.get(f"/api/v1/verify/{code}")).json()
    assert v["genuine"] is True and v["serial"] == "SLC-2026-0001" and v["name"] == "Ali Raza" and v["school"] == "Green Valley School"
    assert (await client.get("/api/v1/verify/not-a-real-code")).json()["genuine"] is False
    assert (await client.get(f"/verify/{code}")).status_code == 200
    assert (await client.get(f"/api/v1/certificates/{slc['id']}")).status_code == 401          # the certificate itself is not public


async def test_struck_off_and_back_with_the_same_number(client, school):
    a = await _admitted(client, school)
    b = await _admitted(client, school, name="Bilal Ahmed", b_form="17301-1234567-9", cnic="17301-1111111-1", mobile="03009998887")
    r = await client.post(f"/api/v1/students/{a['id']}/leave", json={"status": "STRUCK_OFF", "on": school_today().isoformat(), "reason": "Long absence"})
    assert r.status_code == 200
    # the roll number is free again for the section; coming back gives the next one
    back = await client.post(f"/api/v1/students/{a['id']}/readmit", json={"section_id": school["places"][("A", "Class 1")]})
    assert back.status_code == 200 and back.json()["roll_no"] == 3
    s = (await client.get(f"/api/v1/students/{a['id']}")).json()
    assert s["admission_no"] == a["admission_no"] and s["status"] == "ACTIVE" and s["left_on"] is None
    assert (await client.post(f"/api/v1/students/{a['id']}/readmit", json={"section_id": school["places"][("A", "Class 1")]})).status_code == 422
    assert b["roll_no"] == 2
    audit = (await client.get("/api/v1/audit?action=students.readmit")).json()["items"][0]["summary"]
    assert "struck off before" in audit


async def test_logo_and_who_may(client, school, make_user):
    r = await client.post("/api/v1/setup/logo", files={"file": ("logo.png", jpeg(800, 800, "PNG"), "image/png")})
    assert r.status_code == 200
    from PIL import Image
    import io

    logo = await client.get("/school-logo")
    assert logo.status_code == 200 and max(Image.open(io.BytesIO(logo.content)).size) == 400
    assert (await client.get("/api/v1/school")).json()["logo"]
    assert (await client.delete("/api/v1/setup/logo")).status_code == 200
    assert (await client.get("/school-logo")).status_code == 404

    a = await _admitted(client, school)
    await client.post("/api/v1/auth/logout")
    await make_user(username="EMP-0002", roles=("ACCOUNTS",))
    await make_user(username="EMP-0003", roles=("TEACHER",))
    await sign_in(client, "EMP-0002")
    assert (await client.post("/api/v1/setup/logo", files={"file": ("logo.png", jpeg(), "image/png")})).status_code == 403   # setup: admins
    assert (await client.post(f"/api/v1/students/{a['id']}/certificates", json={"kind": "CC", "conduct": "Good"})).status_code == 201  # accounts may
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "EMP-0003")
    assert (await client.post(f"/api/v1/students/{a['id']}/leave", json={"status": "LEFT", "on": school_today().isoformat(), "reason": "Moving"})).status_code == 403
