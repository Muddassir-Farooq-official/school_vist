"""Pages: where each person lands, the menu, the security headers and the health checks."""
from __future__ import annotations

from tests.conftest import sign_in


async def test_signed_out_goes_to_sign_in(client):
    r = await client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    r = await client.get("/home", follow_redirects=False)
    assert r.headers["location"] == "/login?next=/home"
    page = await client.get("/login")
    assert page.status_code == 200 and "Sign in" in page.text and "login.js" in page.text
    assert "script-src 'self'" in page.headers["content-security-policy"] and "<script>" not in page.text


async def test_first_time_goes_to_password_then_home(client, make_user):
    await make_user(must_change=True, roles=("TEACHER",), name="Nadia Hussain")
    await sign_in(client)
    assert (await client.get("/", follow_redirects=False)).headers["location"] == "/account/password"
    assert (await client.get("/home", follow_redirects=False)).headers["location"] == "/account/password"
    page = await client.get("/account/password")
    assert "Choose your own password" in page.text
    await client.post("/api/v1/auth/change-password", json={"current_password": "Start#2026x", "new_password": "Kite#Lahore9"})
    home = await client.get("/home")
    assert home.status_code == 200 and "Nadia" in home.text and "Teacher" in home.text and 'href="/home"' in home.text


async def test_health(client):
    assert (await client.get("/health/live")).json()["status"] == "ok"
    r = await client.get("/health/ready")
    assert r.status_code == 200 and r.json()["version"]
