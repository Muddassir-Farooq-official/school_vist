"""The owner console's link (Phase 0d-1): the key, the status reply, the licence, its warning and read-only, admin resets."""
from __future__ import annotations

from datetime import timedelta

import pytest

from app.console import licence as lic
from tests.conftest import sign_in

KEY = "k" * 40


@pytest.fixture
def console(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "console_token", KEY)
    monkeypatch.setattr(settings, "two_factor_for_admins", False)
    monkeypatch.setattr(lic, "TTL", 0)
    lic.forget()
    yield {"X-Console-Token": KEY}
    lic.forget()


async def test_a_wrong_or_short_key_sees_nothing(client, console, monkeypatch):
    from app.core.config import settings

    assert (await client.get("/internal/console/status")).status_code == 404
    assert (await client.get("/internal/console/status", headers={"X-Console-Token": "x" * 40})).status_code == 404
    assert (await client.get("/internal/console/status", headers=console)).status_code == 200
    monkeypatch.setattr(settings, "console_token", "short")
    assert (await client.get("/internal/console/status", headers={"X-Console-Token": "short"})).status_code == 404


async def test_status_in_the_consoles_shape(client, console, make_user):
    await make_user(username="ADMIN", roles=("ADMIN",))
    await make_user(username="2026-001", roles=("STUDENT",))
    await sign_in(client, "admin")
    s = (await client.get("/internal/console/status", headers=console)).json()
    assert s["version"] and s["kind"] == "school"
    assert s["counts"] == {"students": 1, "staff": 1, "users": 2, "signed_in_last_7_days": 1}
    assert set(s["backups"]) == {"last", "last_ok", "verify", "failed_last_30_days"}
    assert s["licence"]["set"] is False and s["licence"]["state"] == "ACTIVE"
    assert s["setup"]["total"] == 6 and s["setup"]["done"] == 2        # subjects and sections: no classes need them yet
    cat = (await client.get("/internal/console/catalog", headers=console)).json()["modules"]
    assert [m["key"] for m in cat][:3] == ["setup", "admissions", "students"]


def _row(**kw):
    from app.console.models import Licence

    base = dict(id=1, expires_on=None, warn_days=15, grace_days=0, read_only=False, read_only_reason=None, contact=None)
    return Licence(**{**base, **kw})


def test_licence_states():
    day = lic.today()
    assert lic.state_of(None)["state"] == "ACTIVE"
    assert lic.state_of(_row(expires_on=day + timedelta(days=16)), day)["state"] == "ACTIVE"
    st = lic.state_of(_row(expires_on=day + timedelta(days=15)), day)
    assert st["state"] == "EXPIRING" and st["days_left"] == 15
    assert lic.state_of(_row(expires_on=day), day)["state"] == "EXPIRING"
    assert lic.state_of(_row(expires_on=day - timedelta(days=1)), day)["state"] == "READ_ONLY"          # grace 0: the next day
    g = lic.state_of(_row(expires_on=day - timedelta(days=1), grace_days=3), day)
    assert g["state"] == "GRACE" and g["days_left"] == 3
    assert lic.state_of(_row(read_only=True), day)["state"] == "READ_ONLY"


async def test_warning_then_read_only(client, console, make_user):
    await make_user(username="ADMIN", roles=("ADMIN",))
    await make_user(username="EMP-0002", roles=("ACCOUNTS",))
    end = lic.today() + timedelta(days=10)
    r = await client.put("/internal/console/licence", headers=console,
                         json={"customer_name": "AMS School", "plan_code": "FULL", "plan_name": "Full", "expires_on": end.isoformat(),
                               "warn_days": 15, "grace_days": 0, "contact": "0300-0000000"})
    assert r.status_code == 200 and r.json()["state"] == "EXPIRING" and r.json()["days_left"] == 10

    await sign_in(client, "EMP-0002")
    assert (await client.get("/api/v1/licence/banner")).json()["banner"] is None              # only admins are told
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "admin")
    b = (await client.get("/api/v1/licence/banner")).json()["banner"]
    assert b["tone"] == "warn" and "in 10 days" in b["text"] and "0300-0000000" in b["text"]
    assert (await client.post("/api/v1/setup/campuses", json={"name": "Main"})).status_code == 201

    await client.put("/internal/console/licence", headers=console, json={"expires_on": (lic.today() - timedelta(days=1)).isoformat()})
    r = await client.post("/api/v1/setup/campuses", json={"name": "Girls"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "READ_ONLY"
    assert (await client.get("/api/v1/setup")).status_code == 200                              # reading stays open
    assert (await client.post("/api/v1/auth/logout")).status_code in (200, 204)                # signing out still works
    await sign_in(client, "admin")                                                             # and signing in
    await client.put("/internal/console/licence", headers=console, json={"expires_on": (lic.today() + timedelta(days=365)).isoformat()})
    assert (await client.post("/api/v1/setup/campuses", json={"name": "Girls"})).status_code == 201

    audit = (await client.get("/api/v1/audit?action=console.licence")).json()
    assert audit["total"] == 3 and audit["items"][0]["who"] == "Owner console"


async def test_admin_list_and_resets(client, console, make_user):
    await make_user(username="ADMIN", roles=("ADMIN",))
    await make_user(username="EMP-0003", roles=("TEACHER",))
    a = (await client.get("/internal/console/admins", headers=console)).json()["admins"]
    assert [x["username"] for x in a] == ["ADMIN"] and a[0]["two_step"] is False

    r = await client.post("/internal/console/admin-password", headers=console, json={"username": "EMP-0003", "password": "Brand#New2026"})
    assert r.status_code == 422                                                                 # not an admin
    r = await client.post("/internal/console/admin-password", headers=console, json={"username": "admin", "password": "Brand#New2026"})
    assert r.json() == {"ok": True, "username": "ADMIN"}
    assert (await client.post("/api/v1/auth/login", json={"username": "admin", "password": "Start#2026x"})).status_code == 401
    me = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "Brand#New2026"})
    assert me.status_code == 200 and me.json()["must_change_password"] is True

    r = await client.post("/internal/console/admin-two-step-reset", headers=console, json={"username": "admin"})
    assert r.json() == {"ok": True, "username": "ADMIN", "was_on": False}
    assert (await client.get("/api/v1/auth/me")).status_code == 401                            # the reset signs them out
