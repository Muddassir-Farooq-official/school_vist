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


async def test_wrong_address_is_a_page_for_people_and_json_for_scripts(client):
    page = await client.get("/no-such-page", headers={"Accept": "text/html"})
    assert page.status_code == 404 and "text/html" in page.headers["content-type"] and "This page is not here" in page.text
    api = await client.get("/api/v1/no-such-thing", headers={"Accept": "text/html"})
    assert api.status_code == 404 and api.json()["error"]["code"] == "HTTP_404"


async def test_installable_app_and_the_schools_own_name(client, make_user, monkeypatch):
    from app.core.config import settings
    from app.web import brand
    from tests.conftest import sign_in

    monkeypatch.setattr(settings, "two_factor_for_admins", False)
    m = (await client.get("/manifest.webmanifest")).json()
    assert m["display"] == "standalone" and {i["sizes"] for i in m["icons"]} == {"192x192", "512x512"}
    icon = await client.get("/app-icon-192.png")
    assert icon.status_code == 200 and icon.headers["content-type"] == "image/png"
    assert (await client.get("/app-icon-77.png")).status_code == 404
    await make_user(username="ADMIN", roles=("ADMIN",))
    await sign_in(client, "admin")
    await client.put("/api/v1/setup/school", json={"name": "Green Valley School", "short_name": "GVS"})
    brand.forget()
    await client.post("/api/v1/auth/logout")
    login = await client.get("/login")
    assert "Green Valley School" in login.text and "GVS" in login.text and 'id="pw-toggle"' in login.text
    await sign_in(client, "admin")
    home = (await client.get("/home")).text
    assert "GVS" in home and 'class="drawer-section' in home and "Search the menu" in home and 'class="bottom-nav"' in home


async def test_student_and_admission_pages_steps_and_tabs(client, school):
    """Audit step 3: the list, the five admission steps, a student's four tabs and the inquiry steps render; no subtitle shows a stray backslash."""
    from tests.school_fixtures import admit_body, photo
    a = (await client.post("/api/v1/students", json=admit_body(school["places"][("A", "Playgroup")], await photo(client)))).json()
    pages = {"/students": ['id="st-filters"', 'class="sd-table"'],
             "/students/new": ['id="sf-steps"', 'data-step="5"', "Check and admit"],
             f"/students/{a['id']}": ['data-tab="overview"', 'data-tab="family"', 'data-tab="academics"', 'data-tab="edit"', 'data-tab="account"', 'Status &amp; access'],
             "/admissions/new": ['id="ap-steps"', "Check and save"]}
    for path, marks in pages.items():
        r = await client.get(path, headers={"Accept": "text/html"})
        assert r.status_code == 200, path
        assert all(m in r.text for m in marks), path
        assert 'class=\\"' not in r.text, path
