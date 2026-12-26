"""Fee setup (Phase 2a): rules, kinds of fee, amounts per class and campus, students' terms and the one biggest discount."""
from __future__ import annotations

from tests.conftest import sign_in
from tests.school_fixtures import admit_body, photo


async def _admit(client, section, **kw):
    dob = kw.pop("dob", "2019-05-04")
    body = admit_body(section, await photo(client), **kw)
    body["student"]["date_of_birth"] = dob
    r = await client.post("/api/v1/students", json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def _setup(client, school):
    s = (await client.get("/api/v1/fees/setup")).json()
    heads = {h["name"]: h for h in s["heads"]}
    pg = school["classes"]["Playgroup"]["id"]
    items = [{"class_id": pg, "campus_id": school["main"], "head_id": heads["Tuition fee"]["id"], "amount": 5000},
             {"class_id": pg, "campus_id": school["girls"], "head_id": heads["Tuition fee"]["id"], "amount": 6000},
             {"class_id": pg, "campus_id": school["main"], "head_id": heads["Admission fee"]["id"], "amount": 10000},
             {"class_id": pg, "campus_id": school["main"], "head_id": heads["Annual charges"]["id"], "amount": 3000}]
    r = await client.put("/api/v1/fees/amounts", json={"session_id": s["session_id"], "items": items})
    assert r.json() == {"changed": 4}
    return s, heads


async def test_setup_starts_with_the_usual_kinds_and_saves_amounts_per_campus(client, school):
    s, heads = await _setup(client, school)
    assert [h["name"] for h in s["heads"]] == ["Tuition fee", "Admission fee", "Annual charges", "Exam charges"]
    assert heads["Annual charges"]["months"] == [4] and heads["Exam charges"]["months"] == [9, 3] and heads["Tuition fee"]["is_tuition"]
    again = (await client.get("/api/v1/fees/setup")).json()
    assert len(again["amounts"]) == 4 and len(again["heads"]) == 4                      # the usual kinds are added once
    # nothing changed when the same amounts are sent; 0 takes a fee away
    pg = school["classes"]["Playgroup"]["id"]
    one = {"class_id": pg, "campus_id": school["main"], "head_id": heads["Annual charges"]["id"]}
    assert (await client.put("/api/v1/fees/amounts", json={"session_id": s["session_id"], "items": [{**one, "amount": 3000}]})).json()["changed"] == 0
    assert (await client.put("/api/v1/fees/amounts", json={"session_id": s["session_id"], "items": [{**one, "amount": 0}]})).json()["changed"] == 1
    # kinds of fee: months are needed for "in chosen months"; only one tuition fee
    assert (await client.post("/api/v1/fees/heads", json={"name": "Lab charges", "kind": "MONTHS", "months": []})).status_code == 422
    lab = (await client.post("/api/v1/fees/heads", json={"name": "Lab charges", "kind": "MONTHS", "months": [1, 10]})).json()
    assert lab["months"] == [10, 1]
    assert (await client.post("/api/v1/fees/heads", json={"name": "lab charges", "kind": "MONTHLY"})).status_code == 409
    new_tuition = (await client.post("/api/v1/fees/heads", json={"name": "Tuition (new)", "kind": "MONTHLY", "is_tuition": True})).json()
    tuition = [h for h in (await client.get("/api/v1/fees/setup")).json()["heads"] if h["is_tuition"]]
    assert [h["id"] for h in tuition] == [new_tuition["id"]]


async def test_rules_and_the_biggest_discount_off_tuition_only(client, school, monkeypatch):
    from datetime import date

    import app.fees.router as fr
    monkeypatch.setattr(fr, "school_today", lambda: date(2026, 12, 15))          # the months shown run to the session's end
    await _setup(client, school)
    r = await client.put("/api/v1/fees/rules", json={"due_day": 10, "fine_per_day": 50, "fine_cap": 1000, "sibling_percent": 10,
                                                     "staff_child_percent": 50, "bank_name": "HBL", "account_no": "1234-5678"})
    assert r.status_code == 200 and set(r.json()["changed"]) >= {"fine_per_day", "sibling_percent", "bank_name"}
    pg = school["places"][("Main", "Playgroup")]
    elder = await _admit(client, pg, dob="2019-01-01")
    younger = await _admit(client, pg, name="Sara Raza", b_form="17301-1234567-2", dob="2020-06-01")   # same CNIC: same family
    e = (await client.get(f"/api/v1/fees/students/{elder['id']}")).json()
    y = (await client.get(f"/api/v1/fees/students/{younger['id']}")).json()
    assert e["sibling_place"] == 0 and y["sibling_place"] == 1
    assert e["months"][0]["total"] == 5000 and e["months"][0]["discount"] is None
    assert y["months"][0]["discount"] == {"kind": "SIBLING", "label": "Sibling discount 10%", "amount": 500} and y["months"][0]["total"] == 4500
    assert y["admission_fees"] == [{"name": "Admission fee", "amount": 10000}]
    assert y["session"] == "2026-27" and y["months"][-1]["month"] == "2027-03-01"        # only the months of this session
    heads = {h["name"]: h for h in (await client.get("/api/v1/fees/setup")).json()["heads"]}
    await client.put(f"/api/v1/fees/heads/{heads['Annual charges']['id']}", json={"name": "Annual charges", "kind": "MONTHS", "months": [3]})
    y = (await client.get(f"/api/v1/fees/students/{younger['id']}")).json()
    march = y["months"][-1]
    assert {"name": "Annual charges", "amount": 3000} in march["lines"] and march["total"] == 7500        # no discount on annual charges

    # a reason is needed; transport is charged in full; only the biggest discount (staff child 50% beats sibling 10%)
    terms = {"transport": 2000, "staff_child": True, "scholarship_percent": 20, "fixed_discount": 700, "note": ""}
    assert (await client.put(f"/api/v1/fees/students/{younger['id']}", json=terms)).status_code == 422
    assert (await client.put(f"/api/v1/fees/students/{younger['id']}", json={**terms, "note": "Mother teaches Class 1"})).status_code == 200
    m = (await client.get(f"/api/v1/fees/students/{younger['id']}")).json()["months"][0]
    assert m["discount"]["kind"] == "STAFF_CHILD" and m["discount"]["amount"] == 2500 and len(m["could_have"]) == 4
    assert m["total"] == 5000 + 2000 - 2500
    # the eldest leaves: the younger child becomes the eldest studying, so no sibling discount
    from app.students.router import today
    r = await client.post(f"/api/v1/students/{elder['id']}/leave", json={"status": "LEFT", "on": today().isoformat(), "reason": "Moved city"})
    assert r.status_code == 200, r.text
    assert (await client.get(f"/api/v1/fees/students/{younger['id']}")).json()["sibling_place"] == 0


async def test_who_may_change_fees(client, school, make_user):
    s, heads = await _setup(client, school)
    kid = await _admit(client, school["places"][("Main", "Playgroup")])
    await client.post("/api/v1/auth/logout")
    await make_user(username="EMP-0002", roles=("ACCOUNTS",))
    await sign_in(client, "EMP-0002")
    assert (await client.get("/api/v1/fees/setup")).json()["can_change"] is False                # Accounts see the setup
    assert (await client.put("/api/v1/fees/rules", json={"due_day": 5, "fine_per_day": 0, "fine_cap": 0, "sibling_percent": 0, "staff_child_percent": 0})).status_code == 403
    assert (await client.put(f"/api/v1/fees/students/{kid['id']}", json={"transport": 1500, "scholarship_percent": 0, "fixed_discount": 0})).status_code == 200
    await client.post("/api/v1/auth/logout")
    await make_user(username="EMP-0003", roles=("TEACHER",))
    await sign_in(client, "EMP-0003")
    assert (await client.get("/api/v1/fees/setup")).status_code == 403
    assert (await client.get(f"/api/v1/fees/students/{kid['id']}")).status_code == 403


async def test_copy_last_years_fees_with_an_increase(client, school):
    s, heads = await _setup(client, school)
    nxt = (await client.post("/api/v1/setup/sessions", json={"starts_on": "2027-04-01", "ends_on": "2028-03-31", "is_current": False})).json()["id"]
    r = await client.post("/api/v1/fees/amounts/copy", json={"from_session_id": s["session_id"], "to_session_id": nxt, "increase_percent": 10})
    assert r.json() == {"copied": 4}
    got = sorted(a["amount"] for a in (await client.get(f"/api/v1/fees/setup?session_id={nxt}")).json()["amounts"])
    assert got == [3300, 5500, 6600, 11000]
    assert (await client.post("/api/v1/fees/amounts/copy", json={"from_session_id": s["session_id"], "to_session_id": nxt})).status_code == 409
