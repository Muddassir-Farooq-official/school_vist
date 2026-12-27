"""The Fees page, as vist_lms's (11.4): its tiles, the discounts list, and the old Fee setup address."""
from __future__ import annotations

from datetime import date

from tests.conftest import sign_in
from tests.test_challans import _school_with_fees
from tests.test_fees import _admit
from tests.test_payments import on_day  # noqa: F401  (the fixture)


async def test_tiles_count_this_months_billing_collection_and_lateness(client, school, on_day):  # noqa: F811
    await _school_with_fees(client, school)                 # tuition 5000 a month, due by the 10th
    kid = await _admit(client, school["places"][("A", "Playgroup")])
    cid = (await client.post("/api/v1/fees/challans/make", json={"month": "2026-12"})).json()["ids"][0]
    o = (await client.get("/api/v1/fees/overview")).json()
    assert o["billed"] == 5000 and o["collected"] == 0 and o["outstanding"] == 5000 and o["overdue"] == 0 and o["kinds"] >= 3
    assert (await client.post("/api/v1/fees/payments", json={"challan_id": cid, "amount": 2000})).status_code == 201
    on_day(date(2026, 12, 14))                               # past the due day: what is left is overdue
    o = (await client.get("/api/v1/fees/overview")).json()
    assert o["collected"] == 2000 and o["receipts"] == 1 and o["outstanding"] == 3000 and o["overdue"] == 3000 and o["overdue_students"] == 1
    assert o["month"].startswith("December")
    assert kid["id"]


async def test_discounts_list_and_the_page(client, school):
    await _school_with_fees(client, school)
    a = await _admit(client, school["places"][("A", "Playgroup")])
    assert (await client.get("/api/v1/fees/discounts")).json()["items"] == []
    r = await client.put(f"/api/v1/fees/students/{a['id']}", json={"transport": 2500, "scholarship_percent": 50, "fixed_discount": 0,
                                                                  "staff_child": False, "no_sibling_discount": False, "note": "1st in Class 8"})
    assert r.status_code == 200, r.text
    d = (await client.get("/api/v1/fees/discounts")).json()
    assert d["with_discount"] == 1 and d["with_transport"] == 1
    assert d["items"][0]["discounts"] == ["Scholarship 50%"] and d["items"][0]["transport"] == 2500 and d["items"][0]["class"].endswith("- A")
    page = await client.get("/fees", headers={"Accept": "text/html"})
    assert page.status_code == 200 and 'data-tab-panel="discounts"' in page.text and 'id="fx-grid"' in page.text and "fees_hub.js" in page.text
    old = await client.get("/fees/setup", follow_redirects=False)
    assert old.status_code == 302 and old.headers["location"] == "/fees#amounts"


async def test_teachers_do_not_see_the_fees(client, school, make_user):
    await make_user(username="EMP-0009", roles=("TEACHER",))
    await sign_in(client, "EMP-0009")
    assert (await client.get("/api/v1/fees/overview")).status_code == 403
    assert (await client.get("/api/v1/fees/discounts")).status_code == 403
