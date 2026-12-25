"""school_vist is only the School & College edition: the owner console names the product and can't make it a university."""
from __future__ import annotations

import pytest

from app import edition
from app.core.config import settings
from tests.integration.test_fees import _login_admin
from tests.integration.test_owner_console import TOKEN, _signed_in, console  # noqa: F401 - the fixture

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def _fresh():
    edition._cache = None
    yield
    edition._cache = None


async def test_the_edition_is_always_school_and_the_console_names_the_product(console, app_client, admin_user):  # noqa: F811
    c = await _signed_in(console)
    assert (await c.put("/api/products", json={"university": "VIST LMS", "school": "VIST School"})).json()["names"]["school"] == "VIST School"
    r = await c.post("/api/institutes", json={"name": "Green Valley School", "slug": "gvs", "url": "http://127.0.0.1:8001", "token": TOKEN,
                                              "edition": "school"})
    assert r.status_code == 201, r.text
    iid = r.json()["id"]
    e = (await c.get(f"/api/institutes/{iid}/edition")).json()
    assert e["kind"] == "school" and e["product"] == "VIST School" and e["locked"] and settings.school_mode == 1
    assert "&middot; VIST School" in (await app_client.get("/")).text                        # the sign-in page shows the product's name

    r = (await c.put("/api/products", json={"university": "VIST LMS", "school": "ClassDesk"})).json()
    assert r["sent"] == 1 and (await c.get(f"/api/institutes/{iid}/edition")).json()["product"] == "ClassDesk"

    # the university edition is not part of school_vist
    assert (await c.put(f"/api/institutes/{iid}/edition", json={"kind": "university"})).status_code >= 400
    assert (await c.get(f"/api/institutes/{iid}/edition")).json()["kind"] == "school"


async def test_there_is_no_institute_type_setting(app_client, admin_user):
    await _login_admin(app_client)
    rows = (await app_client.get("/api/v1/policy")).json()
    rows = rows if isinstance(rows, list) else rows.get("policies", rows.get("items", []))
    assert "school_mode" not in {x["key"] for x in rows}
    assert (await app_client.get("/dashboard/admin/classes", headers={"accept": "text/html"})).status_code == 200
