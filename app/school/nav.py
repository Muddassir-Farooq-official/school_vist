"""School mode wording in every portal's menu (templates/_nav.html applies `portal_nav`)."""
from __future__ import annotations

import re


WORDS = [("Courses", "Subjects"), ("Course", "Subject"), ("Programs", "Classes"), ("Program", "Class"), ("Semesters", "Classes"),
         ("Semester", "Class")]
HIDE: set[str] = set()                                           # pages hidden from every menu


def school_words(text: str) -> str:
    for old, new in WORDS:
        text = re.sub(rf"\b{old}\b", new, text)
        text = re.sub(rf"\b{old.lower()}\b", new.lower(), text)
    return text


def portal_nav(items):
    """school_vist is always a school: school words in every label."""
    out = []
    for item in items:
        if item.get("slug") in HIDE:
            continue
        item = dict(item)
        if item.get("slug") != "classes":
            item["label"] = school_words(item["label"])
            if item.get("short"):
                item["short"] = school_words(item["short"])
        out.append(item)
    return out


def nav_sections(items) -> list[tuple[str | None, list[dict]]]:
    """The menu as sections: items without a group first (Home ...), then each group in the order it first appears, with
    its items together even when the list mixes them. Setup pages marked `hub` are kept (the menu's search finds them)."""
    order: list[str | None] = [None]
    by: dict[str | None, list[dict]] = {None: []}
    for item in items:
        g = item.get("group")
        if g not in by:
            by[g] = []
            order.append(g)
        by[g].append(item)
    return [(g, by[g]) for g in order if by[g]]
