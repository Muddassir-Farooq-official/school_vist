"""Refunds, credit and previous dues (11.10): approval, credit off the next challan, the deposit, cash book, bringing dues in."""
from __future__ import annotations

from datetime import date

from tests.conftest import sign_in
from tests.test_challans import _school_with_fees
from tests.test_fees import _admit
from tests.test_payments import on_day  # noqa: F401  (the fixture)


async def test_a_refund_waits_then_comes_off_the_next_challan_as_credit(client, school, make_user, on_day):  # noqa: F811
    await _school_with_fees(client, school)                  # tuition 5000 a month
    ali = await _admit(client, school["places"][("A", "Playgroup")])
    await make_user(username="EMP-0007", roles=("ACCOUNTS",), name="Imran Qureshi")
    await sign_in(client, "EMP-0007")
    bad = await client.post("/api/v1/fees/refunds", json={"student_id": ali["id"], "kind": "ADMISSION", "amount": 500, "how": "CASH", "reason": "Cancelled"})
    assert bad.status_code == 422 and "Only Rs 0" in bad.json()["error"]["message"]
    r = (await client.post("/api/v1/fees/refunds", json={"student_id": ali["id"], "kind": "OVERPAID", "amount": 1200, "how": "CREDIT",
                                                         "reference": "HBL scroll 5521", "reason": "Paid at the bank and at the counter"})).json()
    assert r["status"] == "ASKED"
    await sign_in(client, "admin")
    ap = (await client.get("/api/v1/fees/approvals")).json()
    assert ap["count"] == 1 and ap["items"][0]["type"] == "refund" and ap["items"][0]["asked_by"] == "Imran Qureshi"
    assert (await client.post(f"/api/v1/fees/approvals/refunds/{r['id']}", json={"approve": True})).json()["status"] == "CREDITED"
    assert (await client.get(f"/api/v1/fees/refunds/suggest?student_id={ali['id']}")).json()["credit"] == 1200
    cid = (await client.post("/api/v1/fees/challans/make", json={"month": "2026-12"})).json()["ids"][0]
    c = (await client.get(f"/api/v1/fees/challans/{cid}")).json()
    assert c["total"] == 3800 and any(ln["name"] == "Credit (from a refund)" and ln["amount"] == -1200 for ln in c["lines"])
    assert (await client.get(f"/api/v1/fees/refunds/suggest?student_id={ali['id']}")).json()["credit"] == 0
    # cancelling the challan gives the credit back
    await client.post(f"/api/v1/fees/challans/{cid}/cancel", json={"reason": "Made again"})
    assert (await client.get(f"/api/v1/fees/refunds/suggest?student_id={ali['id']}")).json()["credit"] == 1200


async def test_deposit_back_in_cash_shows_in_the_cash_book(client, school, on_day):  # noqa: F811
    await _school_with_fees(client, school)
    heads = (await client.get("/api/v1/fees/setup")).json()
    dep = (await client.post("/api/v1/fees/heads", json={"name": "Security deposit", "kind": "ONCE", "refundable": True})).json()
    assert dep["refundable"]
    await client.put("/api/v1/fees/amounts", json={"session_id": heads["session_id"], "items": [{"class_id": school["classes"]["Playgroup"]["id"], "head_id": dep["id"], "amount": 3000}]})
    ali = await _admit(client, school["places"][("A", "Playgroup")])
    adm = (await client.post(f"/api/v1/fees/challans/admission/{ali['id']}")).json()
    pay = await client.post("/api/v1/fees/payments", json={"challan_id": adm["id"], "amount": adm["total"]})
    assert pay.status_code == 201, pay.text
    s = (await client.get(f"/api/v1/fees/refunds/suggest?student_id={ali['id']}")).json()
    assert s["deposit"] == 3000 and s["admission_paid"] == adm["total"]
    assert (await client.post("/api/v1/fees/refunds", json={"student_id": ali["id"], "kind": "DEPOSIT", "amount": 3500, "how": "CASH", "reason": "Left"})).status_code == 422
    r = (await client.post("/api/v1/fees/refunds", json={"student_id": ali["id"], "kind": "DEPOSIT", "amount": 3000, "how": "CASH", "reason": "Left the school"})).json()
    assert r["status"] == "PAID"                                                           # a school admin's own refund counts at once
    assert (await client.get(f"/api/v1/fees/refunds/suggest?student_id={ali['id']}")).json()["deposit"] == 0
    book = (await client.get("/api/v1/fees/payments?start=2026-12-01&end=2026-12-31")).json()
    assert book["refunded"] == 3000 and book["refunded_cash"] == 3000 and book["refunds"][0]["admission_no"] == ali["admission_no"]


async def test_previous_dues_are_checked_then_go_on_the_next_challan(client, school, on_day):  # noqa: F811
    await _school_with_fees(client, school)
    ali = await _admit(client, school["places"][("A", "Playgroup")])
    rows = [{"admission_no": ali["admission_no"].lower(), "amount": 4500, "note": "Up to Nov 2026"}, {"admission_no": "9999-999", "amount": 100},
            {"admission_no": ali["admission_no"], "amount": 10}]
    chk = (await client.post("/api/v1/fees/previous-dues", json={"rows": rows, "check_only": True})).json()
    assert chk["ready"] == 1 and chk["unknown"] == ["9999-999"] and chk["twice"] == [ali["admission_no"].upper()] and chk["saved"] == 0
    assert (await client.post("/api/v1/fees/previous-dues", json={"rows": rows})).json()["saved"] == 1
    again = (await client.post("/api/v1/fees/previous-dues", json={"rows": rows[:1]})).json()
    assert again["saved"] == 0 and again["already"] == [ali["admission_no"].upper()]
    cid = (await client.post("/api/v1/fees/challans/make", json={"month": "2026-12"})).json()["ids"][0]
    c = (await client.get(f"/api/v1/fees/challans/{cid}")).json()
    assert c["total"] == 9500 and any(ln["name"] == "Previous dues" for ln in c["lines"])
    d = (await client.get("/api/v1/fees/previous-dues")).json()
    assert d["total"] == 4500 and d["waiting"] == 0
    assert date(2026, 12, 3)
