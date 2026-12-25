"""Signing in, the first-time password change, signing out and the limits on guessing."""
from __future__ import annotations

import pytest

from app.auth.usernames import normalize
from app.core.security import password_problem
from tests.conftest import sign_in


@pytest.mark.parametrize("typed,stored", [("+92 300 1234567", "03001234567"), ("0300-1234567", "03001234567"), ("3001234567", "03001234567"),
                                          ("0092300 1234567", "03001234567"), (" emp-0001 ", "EMP-0001"), ("2026-001", "2026-001"),
                                          ("a 12", "A12")])
def test_usernames_have_one_shape(typed, stored):
    assert normalize(typed) == stored


def test_password_rules():
    assert password_problem("short1") and password_problem("abcdefgh") and password_problem("12345678")
    assert password_problem("EMP-0001x9", username="emp-0001")
    assert password_problem("Kite#Lahore9") is None


async def test_parent_signs_in_with_the_mobile_typed_any_way(client, make_user):
    await make_user(username="03001234567", roles=("PARENT",))
    me = await sign_in(client, "+92 300 123 4567")
    assert me["roles"] == ["PARENT"] and me["role_labels"] == ["Parent"]
    assert (await client.get("/api/v1/auth/me")).json()["username"] == "03001234567"


async def test_wrong_password_and_inactive_say_the_same(client, make_user):
    await make_user()
    await make_user(username="EMP-0002", active=False)
    for u, p in (("EMP-0001", "Wrong#2026x"), ("EMP-0002", "Start#2026x"), ("NOBODY", "Start#2026x")):
        r = await client.post("/api/v1/auth/login", json={"username": u, "password": p})
        assert r.status_code == 401 and r.json()["error"]["message"] == "That username and password don't match."


async def test_first_password_change_then_other_browsers_are_signed_out(client, make_user):
    import httpx

    from app.main import app

    await make_user(must_change=True)
    me = await sign_in(client)
    assert me["must_change_password"] is True
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as other:
        await sign_in(other)
        same = await client.post("/api/v1/auth/change-password", json={"current_password": "Start#2026x", "new_password": "Start#2026x"})
        assert same.status_code == 422 and "different" in same.json()["error"]["message"]
        r = await client.post("/api/v1/auth/change-password", json={"current_password": "Start#2026x", "new_password": "Kite#Lahore9"})
        assert r.status_code == 200 and r.json()["must_change_password"] is False
        assert (await client.get("/api/v1/auth/me")).status_code == 200      # this browser stays signed in
        assert (await other.get("/api/v1/auth/me")).status_code == 401       # the other one is signed out
    assert (await client.post("/api/v1/auth/change-password", json={"current_password": "nope", "new_password": "Kite#Lahore9x"})).status_code == 422


async def test_logout(client, make_user):
    await make_user()
    await sign_in(client)
    assert (await client.post("/api/v1/auth/logout")).status_code == 204
    assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_too_many_tries_are_stopped(client, make_user, monkeypatch):
    from app.core.config import settings

    await make_user()
    monkeypatch.setattr(settings, "login_per_username_per_hour", 3)
    for _ in range(3):
        assert (await client.post("/api/v1/auth/login", json={"username": "EMP-0001", "password": "Wrong#1"})).status_code == 401
    r = await client.post("/api/v1/auth/login", json={"username": "EMP-0001", "password": "Start#2026x"})
    assert r.status_code == 429 and "Too many tries" in r.json()["error"]["message"]
