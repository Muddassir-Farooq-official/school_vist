"""Payroll (Phase 5b): gross / 30 for unpaid days, paid leave quota, 3 lates = 1 day, tax, fund, advances in
instalments, typed deductions, joining mid-month, final slips for staff."""
from __future__ import annotations

from datetime import date

import pytest

from tests.conftest import sign_in


@pytest.fixture(autouse=True)
def _day(monkeypatch):
    import app.payroll.router as pr
    import app.staff.router as st
    import app.students.router as sr
    for m in (sr, ):
        monkeypatch.setattr(m, "today", lambda: date(2026, 12, 14))
    monkeypatch.setattr(st, "school_today", lambda: date(2026, 12, 14))
    monkeypatch.setattr(pr, "school_today", lambda: date(2026, 12, 14))


async def _people(client):
    nadia = (await client.post("/api/v1/staff", json={"full_name": "Nadia Hussain", "roles": ["TEACHER"], "joined_on": "2025-08-01", "leave_quota": 2})).json()
    kamran = (await client.post("/api/v1/staff", json={"full_name": "Kamran Ali", "signs_in": False, "roles": [], "joined_on": "2026-11-16"})).json()
    r = await client.put(f"/api/v1/payroll/salaries/{nadia['id']}", json={
        "basic": 30000, "allowances": [{"name": "House rent", "amount": 6000}, {"name": "Medical", "amount": 3000}],
        "tax": 500, "fund_name": "Provident fund", "fund_percent": True, "fund_value": 1, "pay_by": "BANK", "bank_account": "HBL 1234"})
    assert r.status_code == 200 and r.json()["gross"] == 39000, r.text
    assert (await client.put(f"/api/v1/payroll/salaries/{kamran['id']}", json={"basic": 30000})).status_code == 200
    for d, m in (("02", "A"), ("03", "A"), ("04", "L"), ("05", "L"), ("06", "L"), ("07", "L"), ("09", "V"), ("10", "V"), ("11", "V")):
        assert (await client.put("/api/v1/staff-attendance/day", json={"on": f"2026-11-{d}", "marks": [{"user_id": nadia["id"], "mark": m}]})).status_code == 200
    return nadia, kamran


async def test_a_month_worked_out(client, school):
    nadia, kamran = await _people(client)
    assert (await client.post("/api/v1/payroll/advances", json={"user_id": nadia["id"], "amount": 10000, "instalment": 4000, "given_on": "2026-10-20"})).status_code == 200
    assert (await client.post("/api/v1/payroll/runs", json={"month": "2027-01"})).status_code == 422          # not started
    run = (await client.post("/api/v1/payroll/runs", json={"month": "2026-11"})).json()
    assert run["slips"] == 2 and run["no_salary"] == ["Test Person"]
    assert (await client.post("/api/v1/payroll/runs", json={"month": "2026-12"})).status_code == 422          # one draft at a time
    sheet = (await client.get(f"/api/v1/payroll/runs/{run['id']}")).json()
    n = next(s for s in sheet["items"] if s["name"] == "Nadia Hussain")
    # 2 absent + 1 leave beyond the quota of 2 + 4 lates (= 1 day) = 4 days x 39,000 / 30
    assert (n["absent"], n["late"], n["leave"], n["unpaid_leave"], n["cut_days"]) == (2, 4, 3, 1, 4)
    assert (n["gross"], n["absence_cut"], n["tax"], n["fund"], n["advance_cut"], n["net"]) == (39000, 5200, 500, 300, 4000, 29000)
    k = next(s for s in sheet["items"] if s["name"] == "Kamran Ali")
    assert (k["days_employed"], k["joining_cut"], k["net"]) == (15, 15000, 15000)                            # 16 to 30 November
    # a typed deduction; it can't take the slip below nothing
    assert (await client.put(f"/api/v1/payroll/slips/{n['id']}", json={"others": [{"name": "Mobile bill", "amount": 90000}]})).status_code == 422
    s2 = (await client.put(f"/api/v1/payroll/slips/{n['id']}", json={"others": [{"name": "Mobile bill", "amount": 1000}], "note": "Nov bill"})).json()
    assert s2["net"] == 28000
    # the teacher can't see a draft slip
    await client.post("/api/v1/auth/logout")
    me = await sign_in(client, nadia["code"], nadia["password"])
    assert me
    await client.post("/api/v1/auth/change-password", json={"current_password": nadia["password"], "new_password": "Nadia#2026xy"})
    await client.post("/api/v1/auth/logout")
    await sign_in(client, nadia["code"], "Nadia#2026xy")
    assert (await client.get(f"/api/v1/payroll/slips/{n['id']}")).status_code == 403
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "admin")
    assert (await client.post(f"/api/v1/payroll/runs/{run['id']}/final")).status_code == 200
    after = (await client.get(f"/api/v1/payroll/runs/{run['id']}")).json()
    assert next(s for s in after["items"] if s["name"] == "Nadia Hussain")["net"] == 28000                      # typed deduction kept
    adv = (await client.get("/api/v1/payroll/advances")).json()["items"][0]
    assert (adv["recovered"], adv["left"], adv["can_remove"]) == (4000, 6000, False)
    assert (await client.put(f"/api/v1/payroll/slips/{n['id']}", json={"others": []})).status_code == 422       # final: locked
    # December: the next instalment
    dec = (await client.post("/api/v1/payroll/runs", json={"month": "2026-12"})).json()
    d = next(s for s in (await client.get(f"/api/v1/payroll/runs/{dec['id']}")).json()["items"] if s["name"] == "Nadia Hussain")
    assert d["advance_cut"] == 4000 and d["absence_cut"] == 0
    assert (await client.delete(f"/api/v1/payroll/runs/{dec['id']}")).status_code == 200
    # paid; then November can't be opened again
    assert (await client.post(f"/api/v1/payroll/slips/{n['id']}/paid", json={"paid_on": "2026-12-01"})).status_code == 200
    assert (await client.post(f"/api/v1/payroll/runs/{run['id']}/reopen")).status_code == 422
    # the teacher sees her own final slip
    await client.post("/api/v1/auth/logout")
    await sign_in(client, nadia["code"], "Nadia#2026xy")
    mine = (await client.get("/api/v1/payroll-mine")).json()["items"]
    assert [(x["month"], x["net"], x["paid_on"]) for x in mine] == [("2026-11", 28000, "2026-12-01")]
    assert (await client.get(f"/api/v1/payroll/slips/{n['id']}")).json()["others"] == [{"name": "Mobile bill", "amount": 1000}]
    assert (await client.get("/api/v1/payroll/runs")).status_code == 403
