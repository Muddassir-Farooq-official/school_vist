"""Two-step sign-in for school admins (required), the owner's reset, and the audit log."""
from __future__ import annotations

import time

from app.auth import totp
from tests.conftest import sign_in


def test_codes_follow_rfc_6238():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"                  # the RFC's test key "12345678901234567890"
    assert totp.code_at(secret, 59 // 30) == "287082"            # RFC 6238 table, last six digits of 94287082
    step = totp.check(secret, "287082", now=59)
    assert step == 1 and totp.check(secret, "287082", now=59, last_step=step) is None       # a used code can't be used again
    assert totp.check(secret, "000000", now=59) is None and totp.unseal(totp.seal(secret)) == secret


async def _setup(client) -> str:
    s = await client.post("/api/v1/auth/two-factor/setup")
    assert s.status_code == 200, s.text
    assert s.json()["qr_svg"].lstrip().startswith("<svg") and s.json()["uri"].startswith("otpauth://totp/")
    return s.json()["secret"].replace(" ", "")


async def test_an_admin_must_turn_it_on_then_signs_in_with_a_code(client, make_user):
    await make_user(username="ADMIN", roles=("ADMIN",))
    me = await sign_in(client, "admin")
    assert me["two_factor_setup_required"] is True
    blocked = await client.get("/api/v1/audit")
    assert blocked.status_code == 403 and blocked.json()["error"]["details"] == {"two_factor_setup": True}
    assert (await client.get("/home", follow_redirects=False)).headers["location"] == "/account/two-step"
    secret = await _setup(client)
    assert (await client.post("/api/v1/auth/two-factor/enable", json={"code": "123456"})).status_code == 422
    on = await client.post("/api/v1/auth/two-factor/enable", json={"code": totp.code_at(secret, int(time.time() // 30))})
    assert on.status_code == 200 and on.json()["two_factor_on"] is True
    assert (await client.get("/api/v1/audit")).status_code == 200

    await client.post("/api/v1/auth/logout")
    first = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "Start#2026x"})
    assert first.json() == {"two_factor_required": True}
    assert (await client.get("/api/v1/auth/me")).status_code == 401              # the password alone is not a sign-in
    assert (await client.post("/api/v1/auth/two-factor/verify", json={"code": "000000"})).status_code == 422
    ok = await client.post("/api/v1/auth/two-factor/verify", json={"code": totp.code_at(secret, int(time.time() // 30) + 1)})
    assert ok.status_code == 200 and ok.json()["two_factor_on"] is True
    assert (await client.get("/api/v1/auth/me")).status_code == 200


async def test_other_roles_are_not_asked(client, make_user):
    await make_user(roles=("TEACHER",))
    me = await sign_in(client)
    assert me["two_factor_setup_required"] is False
    assert (await client.get("/home")).status_code == 200


async def test_the_owner_resets_it_and_old_sessions_end(client, make_user):
    from scripts.reset_two_factor import main as reset

    await make_user(username="ADMIN", roles=("ADMIN",))
    await sign_in(client, "admin")
    secret = await _setup(client)
    await client.post("/api/v1/auth/two-factor/enable", json={"code": totp.code_at(secret, int(time.time() // 30))})
    assert await reset("admin") == 0
    assert (await client.get("/api/v1/auth/me")).status_code == 401              # signed out everywhere
    me = await sign_in(client, "admin")                                          # the password alone, then set up again
    assert me["two_factor_setup_required"] is True
    assert await reset("nobody") == 1


async def test_audit_log_records_sign_ins_and_failed_tries_for_admins_only(client, make_user, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "two_factor_for_admins", False)
    await make_user(username="ADMIN", roles=("ADMIN",), name="Sana Admin")
    await make_user(username="EMP-0003", roles=("TEACHER",), name="Nadia Hussain")
    bad = await client.post("/api/v1/auth/login", json={"username": "EMP-0003", "password": "nope"}, headers={"User-Agent": "Mozilla/5.0 (Linux; Android 14) Chrome/120.0 Mobile Safari/537.36"})
    assert bad.status_code == 401
    await client.post("/api/v1/auth/login", json={"username": "ghost", "password": "nope"})
    await sign_in(client, "EMP-0003")
    assert (await client.get("/api/v1/audit")).status_code == 403                # a teacher can't read it
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "admin")
    log = (await client.get("/api/v1/audit")).json()
    actions = [i["action"] for i in log["items"]]
    assert actions[:2] == ["auth.sign_in", "auth.sign_out"] and actions.count("auth.sign_in_failed") == 2
    failed = [i for i in log["items"] if i["action"] == "auth.sign_in_failed"]
    assert {f["summary"] for f in failed} == {"Sign-in failed for 'EMP-0003': wrong password", "Sign-in failed for 'GHOST': no such username"}
    assert any(f["device"] == "Chrome on Android" for f in failed)
    only = (await client.get("/api/v1/audit", params={"action": "auth.sign_in_failed", "who": "nadia"})).json()
    assert only["total"] == 1
    page = await client.get("/admin/audit")
    assert page.status_code == 200 and "audit.js" in page.text


def test_server_scripts_run_as_their_own_process():
    """The deploy runs these as separate programs, so they must load every table themselves."""
    import os
    import subprocess
    import sys

    env = {**os.environ, "SV_PW": "Script#Admin-2026"}
    for args in (["scripts/create_admin.py", "--username", "admin", "--password-env", "SV_PW"], ["scripts/reset_two_factor.py", "--username", "admin"]):
        r = subprocess.run([sys.executable, *args], capture_output=True, text=True, env=env, timeout=120)
        assert r.returncode == 0, r.stderr[-800:]
