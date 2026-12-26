"""Fee challans (Phase 2b): the month's challans, the admission challan, arrears moved to the next challan, cancelling."""
from __future__ import annotations

from datetime import date

import pytest

from tests.conftest import sign_in
from tests.test_fees import _admit, _setup


@pytest.fixture
def on_day(monkeypatch):
    import app.fees.challans as ch
    import app.fees.router as fr

    def set_day(d: date):
        monkeypatch.setattr(ch, "school_today", lambda: d)
        monkeypatch.setattr(fr, "school_today", lambda: d)
    set_day(date(2026, 12, 3))
    return set_day


async def _school_with_fees(client, school):
    await _setup(client, school)                     # Playgroup, Main: tuition 5000, admission 10000, annual 3000 (April)
    await client.put("/api/v1/fees/rules", json={"due_day": 10, "fine_per_day": 50, "fine_cap": 500, "sibling_percent": 10, "staff_child_percent": 0,
                                                 "bank_name": "HBL", "account_title": "Green Valley School", "account_no": "0123-456"})


async def test_month_challans_and_the_admission_challan(client, school, on_day):
    await _school_with_fees(client, school)
    pg = school["places"][("Main", "Playgroup")]
    a = await _admit(client, pg, dob="2019-01-01")
    b = await _admit(client, pg, name="Sara Raza", b_form="17301-1234567-2", dob="2020-06-01")
    await _admit(client, school["places"][("Main", "Class 1")], name="No Fee", b_form="17301-1234567-5", cnic="17301-7654321-9",
                 mobile="0300-9998887", previous_school="City School")          # Class 1 has no fees set

    adm = (await client.post(f"/api/v1/fees/challans/admission/{a['id']}")).json()
    assert adm["kind"] == "ADMISSION" and adm["fees"] == 15000 and adm["due_on"] == "2026-12-10" and adm["number"] == "FC-2026-000001"
    assert (await client.post(f"/api/v1/fees/challans/admission/{a['id']}")).status_code == 409

    r = (await client.post("/api/v1/fees/challans/make", json={"month": "2026-12"})).json()
    assert r["made"] == 1 and r["already"] == 1 and r["nothing_count"] == 1          # Sara gets one; Ali has the admission one
    sara = (await client.get(f"/api/v1/fees/challans/{r['ids'][0]}")).json()
    assert sara["fees"] == 4500 and {"name": "Sibling discount 10%", "amount": -500} in sara["lines"]
    assert sara["bank"]["bank_name"] == "HBL" and "Rs 50 for each day late, up to Rs 500" in sara["late_text"] and sara["father_name"] == "Raza Khan"
    assert (await client.post("/api/v1/fees/challans/make", json={"month": "2026-12"})).json()["made"] == 0     # not twice

    listed = (await client.get("/api/v1/fees/challans?month=2026-12")).json()
    assert listed["total"] == 2 and listed["asked"] == 19500 and listed["received"] == 0
    assert (await client.post("/api/v1/fees/challans/make", json={"month": "2027-06"})).status_code == 422          # not that far ahead
    assert (await client.post("/api/v1/fees/challans/make", json={"month": "2027-05"})).status_code == 422          # not in this session


async def test_unpaid_challans_move_on_as_arrears_and_cancelling_brings_them_back(client, school, on_day):
    await _school_with_fees(client, school)
    kid = await _admit(client, school["places"][("Main", "Playgroup")])
    dec = (await client.post("/api/v1/fees/challans/make", json={"month": "2026-12"})).json()["ids"][0]
    on_day(date(2026, 12, 28))
    jan = (await client.post("/api/v1/fees/challans/make", json={"month": "2027-01"})).json()["ids"][0]
    j = (await client.get(f"/api/v1/fees/challans/{jan}")).json()
    assert j["arrears"] == 5000 and j["total"] == 10000 and {"name": "Arrears (December 2026)", "amount": 5000} in j["lines"]
    assert j["due_on"] == "2027-01-10"
    d = (await client.get(f"/api/v1/fees/challans/{dec}")).json()
    assert d["status"] == "CARRIED" and d["balance"] == 0 and d["carried_to"] == jan
    mine = (await client.get(f"/api/v1/fees/challans/student/{kid['id']}")).json()
    assert mine["owed"] == 10000 and [c["status"] for c in mine["items"]] == ["OPEN", "CARRIED"]

    assert (await client.post(f"/api/v1/fees/challans/{jan}/cancel", json={"reason": "x"})).status_code == 422
    assert (await client.post(f"/api/v1/fees/challans/{jan}/cancel", json={"reason": "Wrong month"})).json()["status"] == "CANCELLED"
    assert (await client.get(f"/api/v1/fees/challans/{dec}")).json()["status"] == "OPEN"
    again = (await client.post("/api/v1/fees/challans/make", json={"month": "2027-01"})).json()
    assert again["made"] == 1                                                        # a cancelled challan does not count


async def test_a_challan_made_after_the_due_day_gives_a_week(client, school, on_day):
    await _school_with_fees(client, school)
    await _admit(client, school["places"][("Main", "Playgroup")])
    on_day(date(2026, 12, 15))
    c = (await client.post("/api/v1/fees/challans/make", json={"month": "2026-12"})).json()["ids"][0]
    assert (await client.get(f"/api/v1/fees/challans/{c}")).json()["due_on"] == "2026-12-22"


async def test_who_may_make_and_see_challans(client, school, make_user, on_day):
    await _school_with_fees(client, school)
    await _admit(client, school["places"][("Main", "Playgroup")])
    await client.post("/api/v1/auth/logout")
    await make_user(username="EMP-0002", roles=("ACCOUNTS",))
    await sign_in(client, "EMP-0002")
    made = (await client.post("/api/v1/fees/challans/make", json={"month": "2026-12"})).json()
    assert made["made"] == 1
    printed = (await client.post("/api/v1/fees/challans/print", json={"ids": made["ids"]})).json()["items"][0]
    assert printed["prints"] == 1
    await client.post("/api/v1/auth/logout")
    await make_user(username="EMP-0001", roles=("PRINCIPAL",))
    await sign_in(client, "EMP-0001")
    assert (await client.get("/api/v1/fees/challans?month=2026-12")).json()["total"] == 1
    assert (await client.post("/api/v1/fees/challans/make", json={"month": "2026-12"})).status_code == 403
    await client.post("/api/v1/auth/logout")
    await make_user(username="EMP-0003", roles=("TEACHER",))
    await sign_in(client, "EMP-0003")
    assert (await client.get("/api/v1/fees/challans")).status_code == 403
