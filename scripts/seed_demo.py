"""Sample people for a demo school (deploy --demo, a new site). Never run against a real school.

Every sample login uses the password Demo@12345 and is ready to use (no first-time password change), so a visitor can
try each role straight away.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

import app.models  # noqa: E402,F401 - every table, so links between them resolve

from datetime import date  # noqa: E402

from app.auth.models import Role, User, UserRole  # noqa: E402
from app.school.models import SUGGESTED_GROUPS, Campus, ClassGroup, School, SchoolClass, Section, Session, Subject  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.db import SessionLocal  # noqa: E402
from app.core.security import hash_password  # noqa: E402

PW = "Demo@12345"
PEOPLE = [
    ("EMP-0001", "Saima Akhtar", [Role.PRINCIPAL]),
    ("EMP-0002", "Imran Qureshi", [Role.ACCOUNTS]),
    ("EMP-0003", "Nadia Hussain", [Role.TEACHER]),
    ("EMP-0004", "Bilal Khan", [Role.TEACHER, Role.PARENT]),
    ("03001234567", "Tariq Mehmood", [Role.PARENT]),
    ("2026-001", "Ayesha Tariq", [Role.STUDENT]),
]


# A sample school: two campuses, the 2026-27 session (April to March), Playgroup to Second Year.
LADDER = [("Playgroup", "EARLY"), ("Nursery", "EARLY"), ("Prep", "EARLY")] + [(f"Class {n}", "PRIMARY") for n in range(1, 6)] + \
         [(f"Class {n}", "MIDDLE") for n in range(6, 9)] + [("Class 9", "SSC1"), ("Class 10", "SSC2"), ("First Year", "HSSC1"), ("Second Year", "HSSC2")]
EARLY = [("English", 50, 17, 0), ("Urdu", 50, 17, 0), ("Mathematics", 50, 17, 0)]
PRIMARY = [("English", 100, 33, 0), ("Urdu", 100, 33, 0), ("Mathematics", 100, 33, 0), ("General Science", 100, 33, 0), ("Islamiyat", 50, 17, 0),
           ("Social Studies", 50, 17, 0), ("Computer", 50, 17, 0)]
SSC_ALL = [("English", 75, 25, 0), ("Urdu", 75, 25, 0), ("Islamiyat / Pakistan Studies", 50, 17, 0)]
SSC_GROUP = {"Science": [("Mathematics", 75, 25, 0), ("Physics", 75, 25, 15), ("Chemistry", 75, 25, 15), ("Biology", 75, 25, 15)],
             "Computer Science": [("Mathematics", 75, 25, 0), ("Physics", 75, 25, 15), ("Chemistry", 75, 25, 15), ("Computer Science", 75, 25, 15)],
             "Arts": [("General Mathematics", 75, 25, 0), ("General Science", 75, 25, 0), ("Civics", 75, 25, 0), ("Education", 75, 25, 0)]}
HSSC_ALL = [("English", 100, 33, 0), ("Urdu", 100, 33, 0), ("Islamiyat / Pakistan Studies", 50, 17, 0)]
HSSC_GROUP = {"Pre-Medical": [("Physics", 100, 33, 15), ("Chemistry", 100, 33, 15), ("Biology", 100, 33, 15)],
              "Pre-Engineering": [("Physics", 100, 33, 15), ("Chemistry", 100, 33, 15), ("Mathematics", 100, 33, 0)],
              "ICS": [("Mathematics", 100, 33, 0), ("Physics", 100, 33, 15), ("Computer Science", 100, 33, 25)],
              "I.Com": [("Principles of Accounting", 100, 33, 0), ("Principles of Economics", 100, 33, 0), ("Business Mathematics", 50, 17, 0)],
              "FA": [("Civics", 100, 33, 0), ("Education", 100, 33, 0), ("Economics", 100, 33, 0)]}


async def seed_school(s) -> str:
    if await s.get(School, 1):
        return "the school was already set up"
    s.add(School(id=1, name="AMS School", short_name="AMS", registration_no="Sample-0001", board="BISE Abbottabad", address="Mansehra Road",
                 city="Abbottabad", phone="0992-000000", email="info@example.com", principal_name="Saima Akhtar"))
    main, girls = Campus(name="Main Campus", address="Mansehra Road, Abbottabad", position=0), Campus(name="Girls Campus", address="Jinnahabad, Abbottabad", position=1)
    session = Session(name="2026-27", starts_on=date(2026, 4, 1), ends_on=date(2027, 3, 31), is_current=True)
    s.add_all([main, girls, session])
    await s.flush()
    classes = []
    for i, (name, stage) in enumerate(LADDER):
        c = SchoolClass(name=name, stage=stage, position=i)
        s.add(c)
        classes.append(c)
    await s.flush()
    for a, b in zip(classes, classes[1:]):
        a.next_class_id = b.id
    for c in classes:
        groups = {}
        for j, g in enumerate(SUGGESTED_GROUPS.get(c.stage, [])):
            groups[g] = ClassGroup(class_id=c.id, name=g, position=j)
            s.add(groups[g])
        await s.flush()
        common = EARLY if c.stage == "EARLY" else PRIMARY if c.stage in ("PRIMARY", "MIDDLE") else SSC_ALL if c.stage.startswith("SSC") else HSSC_ALL
        own = SSC_GROUP if c.stage.startswith("SSC") else HSSC_GROUP if c.stage.startswith("HSSC") else {}
        n = 0
        for name, total, passing, practical in common:
            s.add(Subject(class_id=c.id, name=name, total_marks=total, pass_marks=passing, practical_marks=practical, position=n)); n += 1
        for gname, subs in own.items():
            for name, total, passing, practical in subs:
                s.add(Subject(class_id=c.id, group_id=groups[gname].id, name=name, total_marks=total, pass_marks=passing, practical_marks=practical, position=n)); n += 1
        if groups:
            for g in groups.values():
                s.add(Section(session_id=session.id, campus_id=main.id, class_id=c.id, group_id=g.id, letter="A"))
            first = next(iter(groups.values()))
            s.add(Section(session_id=session.id, campus_id=girls.id, class_id=c.id, group_id=first.id, letter="A"))
        else:
            for letter in ("A", "B"):
                s.add(Section(session_id=session.id, campus_id=main.id, class_id=c.id, letter=letter))
            s.add(Section(session_id=session.id, campus_id=girls.id, class_id=c.id, letter="A"))
    return f"{len(classes)} classes, 2 campuses, session 2026-27"


async def main() -> int:
    if not settings.demo_site and settings.app_env == "production":
        raise SystemExit("Not a demo site (DEMO_SITE is not true): no sample data added.")
    pw = hash_password(PW)
    async with SessionLocal() as s:
        made = 0
        for username, name, roles in PEOPLE:
            if (await s.execute(select(User).where(User.username == username))).scalar_one_or_none():
                continue
            u = User(username=username, full_name=name, password_hash=pw, must_change_password=False, is_active=True, token_version=1)
            u.roles = [UserRole(role=r) for r in roles]
            s.add(u)
            made += 1
        school = await seed_school(s)
        await s.commit()
    print(f"Sample data ready: {made} people.")
    print(f"Sample school: {school}.")
    print(f"Sample logins (password {PW} for all; the administrator keeps their own password):")
    for username, name, roles in PEOPLE:
        print(f"    {username:<14} {name} ({', '.join(Role.LABELS[r] for r in roles)})")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
