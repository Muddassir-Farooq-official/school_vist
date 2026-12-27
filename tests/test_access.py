"""Access control (11.8): a custom role gives areas at View or Change; one person's own access; who can; history and undo."""
from __future__ import annotations

from datetime import date, timedelta

from tests.conftest import sign_in


async def _clerk(client, roles=None, office_roles=None):
    body = {"full_name": "Asif Clerk", "roles": roles or [], "office_roles": office_roles or []}
    r = await client.post("/api/v1/staff", json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def _first_sign_in(client, code, pw):
    await client.post("/api/v1/auth/logout")
    assert (await client.post("/api/v1/auth/login", json={"username": code, "password": pw})).status_code == 200
    assert (await client.post("/api/v1/auth/change-password", json={"current_password": pw, "new_password": "Kite#Lahore9"})).status_code == 200


async def test_a_custom_role_gives_its_areas_only(client, school):
    ov = (await client.get("/api/v1/access")).json()
    assert {a["key"] for a in ov["areas"]} >= {"fees", "students", "admissions", "payroll"} and any(t["name"] == "Fee clerk" for t in ov["templates"])
    assert (await client.post("/api/v1/access/roles", json={"name": "Principal", "areas": {}})).status_code == 422          # a built-in name
    assert (await client.post("/api/v1/access/roles", json={"name": "Fee clerk", "areas": {"fees": "full"}})).status_code == 422
    rid = (await client.post("/api/v1/access/roles", json={"name": "Fee clerk", "description": "Counter", "areas": {"fees": "change", "students": "view", "audit": "change"}})).json()["id"]
    role = next(r for r in (await client.get("/api/v1/access")).json()["roles"] if r["id"] == rid)
    assert role["areas"] == {"fees": "change", "students": "view", "audit": "view"}                    # the audit log is view only
    assert (await client.post("/api/v1/staff", json={"full_name": "Nobody", "roles": []})).status_code == 422
    c = await _clerk(client, office_roles=[rid])
    assert next(p for p in (await client.get("/api/v1/access/people")).json()["items"] if p["id"] == c["id"])["office_roles"] == ["Fee clerk"]

    await _first_sign_in(client, c["code"], c["password"])
    assert (await client.get("/api/v1/fees/overview")).status_code == 200                              # Fees: change
    assert (await client.get("/api/v1/fees/payments")).status_code == 200
    assert (await client.put("/api/v1/fees/rules", json={"due_day": 5, "fine_per_day": 0, "fine_cap": 0, "sibling_percent": 0, "staff_child_percent": 0})).status_code == 403   # Fee setup: no
    assert (await client.get("/api/v1/students")).status_code == 200                                   # Students: view
    no = await client.post("/api/v1/students/photos", files={"file": ("p.jpg", b"x", "image/jpeg")})
    assert no.status_code == 403 and "only view Students" in no.json()["error"]["message"]
    assert (await client.get("/api/v1/payroll/salaries")).status_code == 403                           # nothing else
    assert (await client.get("/api/v1/access")).status_code == 403
    assert (await client.get("/api/v1/view-as/people?q=as")).status_code == 403
    menu = (await client.get("/home", headers={"Accept": "text/html"})).text
    assert 'href="/fees/pay"' in menu and 'href="/students"' in menu and 'href="/payroll"' not in menu and 'href="/admin/setup"' not in menu
    assert (await client.get("/fees", headers={"Accept": "text/html"})).status_code == 200
    assert "fees_hub.js" not in (await client.get("/payroll", headers={"Accept": "text/html"})).text and "payroll.js" not in (await client.get("/payroll", headers={"Accept": "text/html"})).text


async def test_own_access_until_a_date_who_can_and_undo(client, school, make_user):
    await make_user(username="EMP-0003", roles=("TEACHER",), name="Nadia Hussain")
    nadia = next(p for p in (await client.get("/api/v1/access/people")).json()["items"] if p["name"] == "Nadia Hussain")
    me = next(p for p in (await client.get("/api/v1/access/people")).json()["items"] if p["is_me"])
    assert (await client.put(f"/api/v1/access/people/{me['id']}", json={"own": {}})).status_code == 403
    past = (date.today() - timedelta(days=1)).isoformat()
    assert (await client.put(f"/api/v1/access/people/{nadia['id']}", json={"own": {"exams": {"level": "change", "until": past}}})).status_code == 422
    soon = (date.today() + timedelta(days=30)).isoformat()
    assert (await client.put(f"/api/v1/access/people/{nadia['id']}", json={"own": {"exams": {"level": "change", "until": soon, "note": "Exam week"}}})).status_code == 200
    p = (await client.get(f"/api/v1/access/people/{nadia['id']}")).json()
    ex = next(a for a in p["areas"] if a["key"] == "exams")
    assert ex["level"] == "change" and ex["from"][0].startswith("own until") and p["own"]["exams"]["note"] == "Exam week"
    w = (await client.get("/api/v1/access/who?area=exams")).json()
    assert any(x["name"] == "Nadia Hussain" and x["level"] == "change" for x in w["items"]) and any("School admin" in x["from"] for x in w["items"])
    hist = (await client.get("/api/v1/access/history")).json()["items"]
    assert "Nadia Hussain: own access Exams and results change" in hist[0]["summary"]
    assert (await client.post(f"/api/v1/access/history/{hist[0]['id']}/undo")).status_code == 200
    assert not (await client.get(f"/api/v1/access/people/{nadia['id']}")).json()["own"]
    assert (await client.post(f"/api/v1/access/history/{hist[0]['id']}/undo")).status_code == 404


async def test_removing_a_role_and_undoing_it_brings_its_people_back(client, school):
    rid = (await client.post("/api/v1/access/roles", json={"name": "Admission desk", "areas": {"admissions": "change"}})).json()["id"]
    c = await _clerk(client, roles=["TEACHER"], office_roles=[rid])
    assert (await client.delete(f"/api/v1/access/roles/{rid}")).status_code == 200
    assert (await client.get(f"/api/v1/access/people/{c['id']}")).json()["office_roles"] == []
    h = (await client.get("/api/v1/access/history")).json()["items"][0]
    assert "removed (1 people had it)" in h["summary"]
    assert (await client.post(f"/api/v1/access/history/{h['id']}/undo")).status_code == 200
    assert (await client.get(f"/api/v1/access/people/{c['id']}")).json()["office_roles"] == [rid]


async def test_only_school_admins(client, school, make_user):
    await make_user(username="EMP-0010", roles=("PRINCIPAL",))
    await sign_in(client, "EMP-0010")
    assert (await client.get("/api/v1/access")).status_code == 403
