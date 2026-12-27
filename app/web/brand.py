"""The school's own name, logo and colour on every page (School setup → The school).

Colour (owner's decision, December 2026: each school's own colour). The school chooses it in setup; until it does, the
main colour of its logo is used, and without a logo a calm blue. From that one colour the page gets its shades (a darker
one for hover, light tints for backgrounds) and a text colour that can be read on it."""
from __future__ import annotations

import colorsys
import re
import time
from pathlib import Path

from app.core.config import settings

_cache: dict = {"at": 0.0, "brand": None}
TTL = 30
DEFAULT = "#2563eb"
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _initials(name: str) -> str:
    words = [w for w in name.replace("-", " ").split() if w[:1].isalpha()]
    return ("".join(w[0] for w in words[:2]) or "S").upper()


def _rgb(hex_: str) -> tuple[float, float, float]:
    h = hex_.lstrip("#")
    return int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255


def _hex(r: float, g: float, b: float) -> str:
    return "#" + "".join(f"{max(0, min(255, round(x * 255))):02x}" for x in (r, g, b))


def _luminance(hex_: str) -> float:
    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = _rgb(hex_)
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def _contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _mix(hex_: str, other: str, amount: float) -> str:
    a, b = _rgb(hex_), _rgb(other)
    return _hex(*(x + (y - x) * amount for x, y in zip(a, b)))


def usable(hex_: str) -> str:
    """The colour, darkened until white text (and links on white) can be read on it (WCAG 4.5:1)."""
    c = hex_ if HEX.match(hex_ or "") else DEFAULT
    for _ in range(20):
        if _contrast(c, "#ffffff") >= 4.5:
            return c.lower()
        c = _mix(c, "#000000", 0.08)
    return c.lower()


def shades(hex_: str) -> dict[str, str]:
    c = usable(hex_)
    return {"accent": c, "accent_hover": _mix(c, "#000000", 0.14), "accent_strong": _mix(c, "#000000", 0.3),
            "accent_soft": _mix(c, "#ffffff", 0.9), "accent_soft_2": _mix(c, "#ffffff", 0.8), "accent_ring": _mix(c, "#ffffff", 0.65)}


def vist_theme(hex_: str) -> str:
    """The same colour variables vist_lms sets from an institute's colour (app/core/brand.py theme_css there), so the
    drawer, buttons and tiles follow the school's colour exactly as they do in vist_lms."""
    c = usable(hex_)
    k, w = "#000000", "#ffffff"
    return (":root{"
            f"--blue-600:{c};--blue-700:{_mix(c, k, .2)};--blue-500:{_mix(c, w, .15)};"
            f"--blue-100:{_mix(c, w, .82)};--blue-50:{_mix(c, w, .92)};"
            f"--sidebar-bg:{_mix(c, k, .62)};--sidebar-bg-alt:{_mix(c, k, .5)};"
            f"--drawer-top:{c};--drawer-bottom:{_mix(c, k, .4)};"
            f"--accent-blue-icon:{c};--accent-blue-bg:{_mix(c, w, .9)};"
            "}")


def logo_colour(path: Path) -> str | None:
    """The main colour of a logo: the most common strong colour (white, black and greys left out)."""
    try:
        from PIL import Image

        with Image.open(path) as src:
            im = src.convert("RGBA")
            im.thumbnail((64, 64))
            counts: dict[tuple[int, int, int], float] = {}
            raw = im.tobytes()
            for i in range(0, len(raw), 4):
                r, g, b, a = raw[i], raw[i + 1], raw[i + 2], raw[i + 3]
                if a < 128:
                    continue
                h, light, sat = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
                if sat < 0.35 or light < 0.12 or light > 0.88:
                    continue
                key = (r // 24 * 24, g // 24 * 24, b // 24 * 24)
                counts[key] = counts.get(key, 0) + sat
            if not counts:
                return None
            r, g, b = max(counts, key=lambda k: counts[k])
            return _hex((r + 12) / 255, (g + 12) / 255, (b + 12) / 255)
    except Exception:
        return None


def chosen_colour(row) -> tuple[str, str]:
    """(the colour used, where it came from: 'chosen', 'logo' or 'default')."""
    if row is not None and HEX.match(getattr(row, "brand_color", "") or ""):
        return row.brand_color.lower(), "chosen"
    if row is not None and row.logo:
        c = logo_colour(Path(settings.storage_local_path) / "branding" / row.logo)
        if c:
            return c, "logo"
    return DEFAULT, "default"


async def current() -> dict:
    if _cache["brand"] is not None and time.monotonic() - _cache["at"] < TTL:
        return _cache["brand"]
    from app.core.db import SessionLocal
    from app.school.models import School

    name, short, logo, ok, colour, source = settings.institute_name or "School", "", "", True, DEFAULT, "default"
    try:
        async with SessionLocal() as s:
            row = await s.get(School, 1)
            if row is not None:
                name, short, logo = row.name or name, row.short_name or "", row.logo or ""
                colour, source = chosen_colour(row)
    except Exception:            # the database is down: the page still shows, with the server's name (not kept)
        ok = False
    sh = shades(colour)
    brand = {"name": name, "short_name": short or name, "initials": _initials(short or name), "has_logo": bool(logo),
             "logo_url": f"/school-logo?v={logo}" if logo else "", "is_demo": settings.demo_site, "theme_color": sh["accent"], "colours": sh,
             "theme_css": vist_theme(colour) if source != "default" else ""}
    if ok:
        _cache.update(at=time.monotonic(), brand=brand)
    return brand


def forget() -> None:
    _cache.update(at=0.0, brand=None)
