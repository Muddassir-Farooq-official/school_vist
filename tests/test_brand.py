"""Design 6: each school's own colour (chosen in setup, else the logo's, else blue), made readable, on every page."""
from __future__ import annotations

from app.web import brand


def test_colours_are_made_readable_and_shaded():
    assert brand.usable("#2563eb") == "#2563eb"                         # already readable on white
    light = brand.usable("#ffd400")                                      # a yellow is darkened until white text reads on it
    assert brand._contrast(light, "#ffffff") >= 4.5
    sh = brand.shades("#0f766e")
    assert sh["accent"] == "#0f766e" and sh["accent_soft"] != sh["accent"] and set(sh) >= {"accent_hover", "accent_soft_2", "accent_ring"}
    assert brand.usable("not a colour") == brand.DEFAULT


async def test_school_colour_from_setup_and_logo(client, school, tmp_path):
    from PIL import Image
    import io
    s = (await client.get("/api/v1/setup")).json()["school"]
    assert s["colour"] == brand.DEFAULT and s["colour_from"] == "default"
    b = io.BytesIO(); Image.new("RGB", (200, 200), (200, 30, 40)).save(b, "PNG")          # a red logo
    assert (await client.post("/api/v1/setup/logo", files={"file": ("l.png", b.getvalue(), "image/png")})).status_code in (200, 201)
    s = (await client.get("/api/v1/setup")).json()["school"]
    assert s["colour_from"] == "logo" and s["logo_colour"].startswith("#") and int(s["logo_colour"][1:3], 16) > 150
    body = {"name": "Green Valley School", "brand_color": "#0f766e"}
    assert (await client.put("/api/v1/setup/school", json=body)).status_code == 200
    assert (await client.put("/api/v1/setup/school", json={**body, "brand_color": "teal"})).status_code == 422
    brand.forget()
    page = (await client.get("/students", headers={"Accept": "text/html"})).text
    # vist_lms's look (11.0): its stylesheets, and the drawer and buttons in the school's colour as vist_lms does it
    assert "--accent: #0f766e" in page and "/static/css/vist-dashboard.css" in page and "--drawer-top:#0f766e" in page


def test_the_phone_menu_opens():
    """app.js marks the open menu with the class drawer-open on #drawer; ui.css must slide that in (6.0 fix)."""
    from pathlib import Path
    css = Path("static/css/ui.css").read_text()
    js = Path("static/js/app.js").read_text()
    assert 'drawer.classList.add("drawer-open")' in js and ".drawer.drawer-open { transform: none; }" in css
