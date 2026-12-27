"""Fines and charges (11.9): give to one or many, onto the next or the open challan, by the day, let off with approval."""
from __future__ import annotations

from datetime import date

from tests.conftest import sign_in
from tests.test_challans import _school_with_fees
from tests.test_fees import _admit
from tests.test_payments import on_day  # noqa: F401  (the fixture)


async def _items(client):
    return {i["name"]: i for i in (await client.get("/api/v1/fees/charge-items")).json()["items"]}


async def test_a_fine_goes_on_the_next_challan_and_a_charge_on_the_open_one(client, school, on_day):  # noqa: F811
    await _school_with_fees(client, school)                 # Playgroup tuition 5000
    pg = school["places"][("A", "Playgroup")]
    ali = await _admit(client, pg)
    sara = await _admit(client, pg, name="Sara Raza", b_form="17301-1234567-2")
    it = await _items(client)
    assert {"Late coming", "Lost ID card", "Lunch (by the day)"} <= set(it) and it["Lunch (by the day)"]["per_day"]
    assert (await client.post("/api/v1/fees/charges", json={"student_ids": [ali["id"]], "item_id": it["Discipline"]["id"], "amount": 300})).status_code == 422   # why
    r = await client.post("/api/v1/fees/charges", json={"student_ids": [ali["id"]], "item_id": it["Discipline"]["id"], "amount": 300, "note": "Fight in class"})
    assert r.status_code == 201 and r.json()["count"] == 1
    # a trip for the whole section, the lunch by the day for one
    t = (await client.post("/api/v1/fees/charges", json={"section_id": pg, "item_id": it["Trip or event"]["id"], "amount": 1500, "batch": "Trip to Murree"})).json()
    assert t["count"] == 2
    lunch = (await client.post("/api/v1/fees/charges", json={"student_ids": [sara["id"]], "item_id": it["Lunch (by the day)"]["id"], "amount": 120, "days": 10})).json()
    assert lunch["amount"] == 1200
    listed = (await client.get(f"/api/v1/fees/charges?student_id={ali['id']}")).json()
    assert listed["waiting"] == 2 and listed["waiting_amount"] == 1800

    ids = (await client.post("/api/v1/fees/challans/make", json={"month": "2026-12"})).json()["ids"]
    by = {}
    for cid in ids:
        c = (await client.get(f"/api/v1/fees/challans/{cid}")).json()
        by[c["student"] if "student" in c else c.get("student_name", cid)] = c
    totals = sorted(c["total"] for c in by.values())
    assert totals == [5000 + 1500 + 300, 4500 + 1500 + 1200]               # Sara is the younger sister: 10% off her tuition
    lines = [ln["name"] for c in by.values() for ln in c.get("lines", [])]
    assert "Trip or event: Trip to Murree" in lines and "Lunch (by the day) (10 days)" in lines and "Discipline" in lines
    assert (await client.get(f"/api/v1/fees/charges?student_id={ali['id']}")).json()["waiting"] == 0

    # a charge now: onto the open challan
    now = (await client.post("/api/v1/fees/charges", json={"student_ids": [ali["id"]], "item_id": it["Books"]["id"], "amount": 800, "now": True})).json()
    assert now["on_open_challan"] == 1
    mine = (await client.get(f"/api/v1/fees/challans/student/{ali['id']}")).json()
    assert mine["owed"] == 5000 + 1500 + 300 + 800


async def test_letting_off_waits_for_a_school_admin(client, school, make_user, on_day):  # noqa: F811
    await _school_with_fees(client, school)
    ali = await _admit(client, school["places"][("A", "Playgroup")])
    it = await _items(client)
    fine = (await client.post("/api/v1/fees/charges", json={"student_ids": [ali["id"]], "item_id": it["Lost ID card"]["id"], "amount": 200, "note": "Lost it"})).json()["ids"][0]
    cid = (await client.post("/api/v1/fees/challans/make", json={"month": "2026-12"})).json()["ids"][0]
    await make_user(username="EMP-0007", roles=("ACCOUNTS",), name="Imran Qureshi")
    await sign_in(client, "EMP-0007")
    assert (await client.post(f"/api/v1/fees/charges/{fine}/cancel", json={"reason": "mistake"})).status_code == 422     # on a challan already
    assert (await client.post(f"/api/v1/fees/charges/{fine}/let-off", json={"reason": "Card found"})).json()["result"] == "asked"
    assert (await client.get("/api/v1/fees/approvals")).status_code == 403
    assert (await client.get(f"/api/v1/fees/challans/student/{ali['id']}")).json()["owed"] == 5200       # still owed until approved
    await sign_in(client, "admin")
    ap = (await client.get("/api/v1/fees/approvals")).json()
    assert ap["count"] == 1 and ap["items"][0]["asked_by"] == "Imran Qureshi" and ap["items"][0]["let_off_reason"] == "Card found"
    assert (await client.post(f"/api/v1/fees/approvals/charges/{fine}", json={"approve": False})).status_code == 422        # why not
    assert (await client.post(f"/api/v1/fees/approvals/charges/{fine}", json={"approve": True})).json()["status"] == "LET_OFF"
    c = (await client.get(f"/api/v1/fees/challans/{cid}")).json()
    assert c["total"] == 5000 and any(ln["name"] == "Let off: Lost ID card" and ln["amount"] == -200 for ln in c["lines"])
    # cancelling a challan puts its fines back to wait for the next one
    other = (await client.post("/api/v1/fees/charges", json={"student_ids": [ali["id"]], "item_id": it["Uniform"]["id"], "amount": 2500, "now": True})).json()
    assert other["on_open_challan"] == 1
    assert (await client.post(f"/api/v1/fees/challans/{cid}/cancel", json={"reason": "Made again"})).status_code == 200
    assert (await client.get(f"/api/v1/fees/charges?student_id={ali['id']}&status=WAITING")).json()["waiting"] == 1
    assert date(2026, 12, 3)
