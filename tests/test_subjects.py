"""The Subjects page (11.2, as vist_lms's Courses): the catalog with codes, the curriculum per class, teacher performance."""
from __future__ import annotations


async def test_catalog_and_curriculum(client, school):
    cls = school["classes"]
    pg = cls["Playgroup"]["id"]
    assert (await client.post(f"/api/v1/setup/classes/{pg}/subjects", json={"name": "English"})).status_code == 201
    assert (await client.post(f"/api/v1/setup/classes/{cls['Class 1']['id']}/subjects", json={"name": "english"})).status_code == 201
    cat = (await client.get("/api/v1/subjects/catalog")).json()
    eng = [c for c in cat["items"] if c["name"].lower() == "english"]
    assert len(eng) == 1 and eng[0]["code"] == "ENG" and eng[0]["classes"] == ["Playgroup", "Class 1"]          # one English, two classes
    # add to the catalog with a typed code and one made from the name
    assert (await client.post("/api/v1/subjects/catalog", json={"name": "Nazra Quran"})).json()["code"] == "NAZ"
    r = await client.post("/api/v1/subjects/catalog", json={"name": "Moral Education", "code": "me 1"})
    assert r.json()["code"] == "ME1"
    assert (await client.post("/api/v1/subjects/catalog", json={"name": "Drawing", "code": "ENG"})).status_code == 409
    assert (await client.post("/api/v1/subjects/catalog", json={"name": "english"})).status_code == 409
    # the curriculum: put Nazra into Playgroup; not twice
    naz = next(c for c in (await client.get("/api/v1/subjects/catalog")).json()["items"] if c["code"] == "NAZ")
    assert (await client.post("/api/v1/subjects/curriculum", json={"class_id": pg, "catalog_id": naz["id"], "total_marks": 50, "pass_marks": 17})).status_code == 201
    assert (await client.post("/api/v1/subjects/curriculum", json={"class_id": pg, "catalog_id": naz["id"]})).status_code == 409
    cur = (await client.get(f"/api/v1/subjects/curriculum?class_id={pg}")).json()
    assert [(s["code"], s["total_marks"]) for s in cur["subjects"]] == [("ENG", 100), ("NAZ", 50)]
    assert next(c for c in cur["classes"] if c["name"] == "Playgroup")["subjects"] == 2
    # renaming in the catalog renames it in every class; a taught subject can't be removed
    assert (await client.patch(f"/api/v1/subjects/catalog/{eng[0]['id']}", json={"name": "English Language", "code": "ENG"})).status_code == 200
    assert [s["name"] for s in (await client.get(f"/api/v1/subjects/curriculum?class_id={pg}")).json()["subjects"]][0] == "English Language"
    assert (await client.delete(f"/api/v1/subjects/catalog/{eng[0]['id']}")).status_code == 422
    me = next(c for c in (await client.get("/api/v1/subjects/catalog")).json()["items"] if c["code"] == "ME1")
    assert (await client.delete(f"/api/v1/subjects/catalog/{me['id']}")).status_code == 200
    perf = (await client.get("/api/v1/subjects/performance")).json()
    assert perf["items"] == [] and perf["exam"] is None
