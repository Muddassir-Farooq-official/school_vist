"""Fee payments (Phase 2c): full and part payments, the late fine of the day paid (and letting it off with a reason),
receipts, cancelling, the cash book, who has not paid, the parent's view and the home numbers."""
from __future__ import annotations

from datetime import date

import pytest

from tests.conftest import sign_in
from tests.test_challans import _school_with_fees
from tests.test_fees import _admit


@pytest.fixture
def on_day(monkeypatch):
    import app.fees.challans as ch
    import app.fees.payments as pm
    import app.fees.router as fr

    def set_day(d: date):
        for m in (ch, pm, fr):
            monkeypatch.setattr(m, "school_today", lambda d=d: d)
    set_day(date(2026, 12, 3))
    return set_day


async def _one_challan(client, school):
    await _school_with_fees(client, school)                 # due day 10, Rs 50 a day, at most Rs 500
    kid = await _admit(client, school["places"][("Main", "Playgroup")])
    cid = (await client.post("/api/v1/fees/challans/make", json={"month": "2026-12"})).json()["ids"][0]
    return kid, cid


async def test_part_then_full_payment_with_the_late_fine(client, school, on_day):
    kid, cid = await _one_challan(client, school)
    # on time: no fine; a part payment
    r = await client.post("/api/v1/fees/payments", json={"challan_id": cid, "amount": 2000})
    assert r.status_code == 201, r.text
    first = r.json()
    assert first["receipt_no"] == "RC-2026-000001" and first["challan_status"] == "PART" and first["balance"] == 3000
    assert (await client.post("/api/v1/fees/payments", json={"challan_id": cid, "amount": 3500})).status_code == 422     # more than is left

    on_day(date(2026, 12, 14))                                # 4 days late: Rs 200
    d = (await client.get(f"/api/v1/fees/due/{cid}")).json()
    assert d["fine_due"] == 200 and d["days_late"] == 4 and d["balance"] == 3000 and len(d["payments"]) == 1
    assert (await client.post("/api/v1/fees/payments", json={"challan_id": cid, "amount": 3000})).status_code == 422     # the fine, or why not
    assert (await client.post("/api/v1/fees/payments", json={"challan_id": cid, "amount": 3000, "fine": 300})).status_code == 422
    r = (await client.post("/api/v1/fees/payments", json={"challan_id": cid, "amount": 3000, "fine": 50, "waive_reason": "Principal allowed"})).json()
    assert r["challan_status"] == "PAID" and r["fine"] == 50 and r["fine_due"] == 200
    rc = (await client.get(f"/api/v1/fees/payments/{r['id']}")).json()
    assert rc["student"] == "Ali Raza" and rc["left"] == 0 and rc["waive_reason"] == "Principal allowed"
    assert (await client.post("/api/v1/fees/payments", json={"challan_id": cid, "amount": 1})).status_code == 422       # paid in full

    book = (await client.get("/api/v1/fees/payments?start=2026-12-01&end=2026-12-31")).json()
    assert book["total"] == 5050 and book["fines"] == 50 and book["by_method"]["CASH"] == 5050 and book["count"] == 2
    mine = (await client.get(f"/api/v1/fees/challans/student/{kid['id']}")).json()
    assert mine["owed"] == 0 and mine["items"][0]["status"] == "PAID"


async def test_fine_cap_bank_payment_and_cancelling(client, school, on_day):
    kid, cid = await _one_challan(client, school)
    on_day(date(2027, 1, 30))                                 # 51 days late: capped at Rs 500
    assert (await client.get(f"/api/v1/fees/due/{cid}")).json()["fine_due"] == 500
    body = {"challan_id": cid, "amount": 5000, "fine": 0, "waive_reason": "Paid at the bank on 9 Dec", "method": "BANK", "paid_on": "2026-12-09"}
    assert (await client.post("/api/v1/fees/payments", json=body)).status_code == 422                                  # the bank's number
    assert (await client.post("/api/v1/fees/payments", json={**body, "reference": "SCR-881", "paid_on": "2027-02-01"})).status_code == 422   # future
    r = (await client.post("/api/v1/fees/payments", json={**body, "reference": "SCR-881"})).json()
    assert r["fine_due"] == 0 and r["challan_status"] == "PAID" and r["method"] == "BANK"         # paid at the bank before the due date: no fine
    assert (await client.post(f"/api/v1/fees/payments/{r['id']}/cancel", json={"reason": "Wrong student"})).json()["cancelled"] is True
    d = (await client.get(f"/api/v1/fees/due/{cid}")).json()
    assert d["status"] == "OPEN" and d["balance"] == 5000 and d["fine_due"] == 500
    book = (await client.get("/api/v1/fees/payments?start=2026-12-01&end=2026-12-31")).json()
    assert book["total"] == 0 and book["items"][0]["cancelled"] is True


async def test_defaulters_parent_view_and_home(client, school, on_day):
    kid, cid = await _one_challan(client, school)
    assert (await client.get("/api/v1/fees/defaulters")).json()["count"] == 0              # not due yet
    on_day(date(2026, 12, 12))
    df = (await client.get("/api/v1/fees/defaulters")).json()
    assert df["count"] == 1 and df["owed"] == 5000 and df["items"][0]["fine_due"] == 100 and df["items"][0]["days_late"] == 2
    await client.post("/api/v1/fees/payments", json={"challan_id": cid, "amount": 1000, "fine": 100})
    home = (await client.get("/api/v1/home")).json()
    assert home["fees"] == {"today": 1100, "month": 1100, "owed": 4000, "defaulters": 1, "month_name": "December 2026"}
    found = (await client.get("/api/v1/fees/due?q=ali")).json()["items"]
    assert found[0]["balance"] == 4000 and found[0]["fine_due"] == 0                        # the fine of the day is already paid

    # the parent: their child's fees, the challan to print, the receipts; not someone else's
    await client.post("/api/v1/auth/logout")
    from sqlalchemy import update

    from app.auth.models import User
    from app.core.db import SessionLocal
    from app.core.security import hash_password
    async with SessionLocal() as s:            # the parent's sign-in made at admission, with a known password
        await s.execute(update(User).where(User.username == "03001112223").values(password_hash=hash_password("Start#2026x"), must_change_password=False))
        await s.commit()
    await sign_in(client, "03001112223")
    mine = (await client.get("/api/v1/fees/my")).json()["children"][0]
    assert mine["owed"] == 4000 and mine["open"][0]["late"] is True and len(mine["receipts"]) == 1
    card = (await client.get("/api/v1/home")).json()["children"][0]["fees"]
    assert card["owed"] == 4000 and card["late"] is True and card["challan_id"] == cid
    assert (await client.post("/api/v1/fees/my/print", json={"ids": [cid]})).json()["items"][0]["number"].startswith("FC-")
    assert (await client.get(f"/api/v1/fees/payments/{mine['receipts'][0]['id']}")).status_code == 200
    assert (await client.post("/api/v1/fees/challans/print", json={"ids": [cid]})).status_code == 403
    assert (await client.post("/api/v1/fees/payments", json={"challan_id": cid, "amount": 1})).status_code == 403
    assert (await client.get("/api/v1/fees/defaulters")).status_code == 403
