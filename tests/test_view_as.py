"""View as and Other offices (11.7): a school admin sees someone's screens read-only; opens an office's menu and home."""
from __future__ import annotations

from tests.conftest import sign_in


async def test_view_as_is_read_only_and_logged(client, school, make_user):
    await make_user(username="EMP-0003", roles=("TEACHER",), name="Nadia Hussain", must_change=True)
    await make_user(username="EMP-0004", roles=("ADMIN",), name="Second Admin")
    found = (await client.get("/api/v1/view-as/people?q=nadia")).json()["items"]
    nadia = next(x for x in found if x["name"] == "Nadia Hussain")
    assert nadia["can_view"] and nadia["roles"] == ["Teacher"]
    other = next(x for x in (await client.get("/api/v1/view-as/people?q=second")).json()["items"])
    assert not other["can_view"] and "cannot be viewed" in other["why_not"]
    assert (await client.post("/api/v1/view-as/start", json={"user_id": other["id"]})).status_code == 403

    r = await client.post("/api/v1/view-as/start", json={"user_id": nadia["id"]})
    assert r.status_code == 200 and r.json()["minutes"] == 30
    me = (await client.get("/api/v1/auth/me")).json()
    assert me["full_name"] == "Nadia Hussain"                                   # her screens, though she must still change her password
    assert (await client.get("/api/v1/view-as/now")).json() == {"viewing": True, "name": "Nadia Hussain"}
    home = await client.get("/home", headers={"Accept": "text/html"}, follow_redirects=False)
    assert home.status_code == 200 and "read-only" in home.text and 'id="va-exit"' in home.text
    assert (await client.get("/api/v1/home")).status_code == 200
    # nothing can be changed, not even her own things; the admin's pages are not hers
    no = await client.post("/api/v1/auth/change-password", json={"current_password": "x", "new_password": "Kite#Lahore9"})
    assert no.status_code == 403 and no.json()["error"]["code"] == "VIEW_ONLY"
    assert (await client.put("/api/v1/setup/school", json={"name": "X"})).status_code == 403
    assert (await client.get("/api/v1/choices/all")).status_code == 403
    assert (await client.post("/api/v1/view-as/start", json={"user_id": nadia["id"]})).status_code == 403     # refused: a change while viewing

    assert (await client.post("/api/v1/view-as/stop")).json()["redirect"] == "/admin/view-as"
    assert (await client.get("/api/v1/auth/me")).json()["full_name"] != "Nadia Hussain"
    assert (await client.put("/api/v1/setup/school", json={"name": "Green Valley School"})).status_code == 200
    log = (await client.get("/api/v1/audit?q=view")).json()
    text = " ".join(i.get("summary", "") for i in log.get("items", []))
    assert "Viewing as Nadia Hussain" in text and "Stopped viewing as Nadia Hussain" in text


async def test_only_school_admins_view_as(client, school, make_user):
    await make_user(username="EMP-0010", roles=("PRINCIPAL",), name="Saima Akhtar")
    await sign_in(client, "EMP-0010")
    assert (await client.get("/api/v1/view-as/people?q=sa")).status_code == 403
    assert (await client.get("/admin/view-as", headers={"Accept": "text/html"})).status_code in (200, 403)


async def test_other_offices_show_that_offices_menu_and_home(client, school):
    r = await client.get("/office/accounts", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/home"
    page = await client.get("/home", headers={"Accept": "text/html"})
    assert "Accounts office" in page.text and 'href="/office/leave"' in page.text and 'href="/admin/setup"' not in page.text
    assert (await client.get("/api/v1/home")).json()["roles"] == ["ACCOUNTS"]
    assert (await client.put("/api/v1/setup/school", json={"name": "Green Valley School"})).status_code == 200     # still a school admin's rights
    await client.get("/office/leave")
    assert (await client.get("/api/v1/home")).json()["roles"] == ["ADMIN"]
    assert 'href="/admin/setup"' in (await client.get("/home", headers={"Accept": "text/html"})).text
