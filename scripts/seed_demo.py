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


# ------------------------------------------------------------------ sample students (Phase 1a)
BOYS = ["Ali", "Hamza", "Bilal", "Usman", "Hassan", "Zain", "Ahmed", "Saad", "Faizan", "Umar", "Haris", "Danish", "Arham", "Ibrahim", "Rayyan"]
GIRLS = ["Ayesha", "Fatima", "Zainab", "Maryam", "Hira", "Sana", "Amna", "Iqra", "Laiba", "Areeba", "Hafsa", "Noor", "Eman", "Mahnoor", "Alishba"]
FATHERS = ["Tariq Mehmood", "Khalid Hussain", "Asif Iqbal", "Naveed Akhtar", "Shahid Khan", "Javed Iqbal", "Imtiaz Ahmed", "Zahid Mehmood",
           "Sajid Ali", "Waqar Yousaf", "Kamran Shah", "Rashid Minhas", "Farooq Azam", "Nadeem Abbasi", "Aftab Ahmed", "Pervaiz Akhtar"]


def _sample_photo(seed: int, girl: bool) -> str:
    """A plain drawn figure (not a real person) as the sample student's photo."""
    from PIL import Image, ImageDraw

    from app.students.service import photo_dir

    bg = [(219, 234, 254), (220, 252, 231), (254, 243, 199), (243, 232, 255)][seed % 4]
    img = Image.new("RGB", (300, 370), bg)
    d = ImageDraw.Draw(img)
    fg = (100, 116, 139)
    d.ellipse((95, 70, 205, 180), fill=fg)
    d.rounded_rectangle((60, 200, 240, 400), radius=70, fill=fg)
    if girl:
        d.pieslice((85, 60, 215, 200), 180, 360, fill=(71, 85, 105))
    import uuid as _uuid

    name = f"{_uuid.uuid4().hex}.jpg"
    img.save(photo_dir() / name, "JPEG", quality=80)
    return name


async def seed_students(s) -> str:
    from sqlalchemy import func, text

    from app.students.models import Family, Student

    if (await s.execute(select(func.count()).select_from(Student))).scalar_one():
        return "students were already there"
    cur = (await s.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    if cur is None:
        return "no current session"
    secs = (await s.execute(select(Section, SchoolClass).join(SchoolClass, SchoolClass.id == Section.class_id)
                            .where(Section.session_id == cur.id).order_by(SchoolClass.position, Section.letter))).all()
    first_class = (await s.execute(select(SchoolClass.id).order_by(SchoolClass.position).limit(1))).scalar_one()
    users = {u.username: u for u in (await s.execute(select(User))).scalars()}
    year, serial, n = cur.starts_on.year, 0, 0
    families: list[Family] = []

    def family(i: int, father: str, mobile: str, parent=None) -> Family:
        f = Family(guardian_cnic=f"13101-{1000000 + i:07d}-{i % 10}", father_name=father, mobile=mobile, address=f"House {10 + i}, Abbottabad",
                   mother_name=["Shazia", "Rubina", "Nasreen", "Samina", "Farzana", "Kausar"][i % 6] + " Bibi", parent_user_id=parent.id if parent else None)
        s.add(f)
        families.append(f)
        return f

    tariq = family(0, "Tariq Mehmood", "03001234567", users.get("03001234567"))
    bilal = family(1, "Bilal Khan", "03111234567", users.get("EMP-0004"))
    for i in range(2, 40):
        family(i, FATHERS[i % len(FATHERS)], f"0300{5550000 + i:07d}")
    await s.flush()
    by_class: dict = {}
    for sec, cls in secs:
        by_class.setdefault(cls.id, []).append((sec, cls))
    for k, (sec, cls) in enumerate(x for v in by_class.values() for x in v):
        for j in range(2):                                    # two children in each section
            n += 1
            serial += 1
            girl = (k + j) % 2 == 1
            if n == 1:
                fam, name, girl = tariq, "Ayesha Tariq", True
            elif n == 2:
                fam, name = bilal, ("Hamza Bilal")
                girl = False
            else:
                fam = families[2 + (n * 7) % (len(families) - 2)]
                name = (GIRLS if girl else BOYS)[n % 15] + " " + fam.father_name.split()[-1]
            age = 3 + cls.position
            st = Student(admission_no=f"{year}-{serial:03d}", admission_year=year, admission_serial=serial, admitted_on=cur.starts_on,
                         full_name=name, gender="F" if girl else "M", admitted_class=cls.name, date_of_birth=date(year - age, 1 + n % 12, 1 + n % 27),
                         b_form=f"13101-{2000000 + n:07d}-{n % 10}", family_id=fam.id, campus_id=sec.campus_id, section_id=sec.id, roll_no=j + 1,
                         previous_school="" if cls.id == first_class else "Sample Model School", photo=_sample_photo(n, girl),
                         blood_group=["A+", "B+", "O+", "AB+", ""][n % 5], user_id=users["2026-001"].id if n == 1 and "2026-001" in users else None)
            s.add(st)
    await s.execute(text("INSERT INTO admission_counters (year, last) VALUES (:y, :n) ON CONFLICT (year) DO UPDATE SET last = :n"), {"y": year, "n": serial})
    return f"{n} students in {len(families)} families"


# ------------------------------------------------------------------ sample admissions (Phase 1b)
async def seed_admissions(s) -> str:
    from decimal import Decimal

    from sqlalchemy import func, text

    from app.admissions.models import AdmissionClass, Applicant, Examiner, Seats, Step

    if (await s.execute(select(func.count()).select_from(Applicant))).scalar_one():
        return "applicants were already there"
    cur = (await s.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    fy = (await s.execute(select(SchoolClass).where(SchoolClass.stage == "HSSC1").order_by(SchoolClass.position).limit(1))).scalar_one_or_none()
    c1 = (await s.execute(select(SchoolClass).where(SchoolClass.name == "Class 1"))).scalar_one_or_none()
    main = (await s.execute(select(Campus).order_by(Campus.position).limit(1))).scalar_one_or_none()
    if cur is None or fy is None or main is None:
        return "no current session, Class 11 or campus"
    pm = (await s.execute(select(ClassGroup).where(ClassGroup.class_id == fy.id, ClassGroup.name == "Pre-Medical"))).scalar_one_or_none()
    nadia = (await s.execute(select(User).where(User.username == "EMP-0003"))).scalar_one_or_none()
    a_fy = AdmissionClass(session_id=cur.id, class_id=fy.id, test_total=100, interview_total=20, test_when="Saturday 9:00 AM", test_place="Main hall")
    s.add(a_fy)
    if c1 is not None:
        s.add(AdmissionClass(session_id=cur.id, class_id=c1.id, test_total=50, test_when="Monday 10:00 AM", test_place="Room 4"))
    await s.flush()
    if nadia is not None:
        s.add(Examiner(admission_class_id=a_fy.id, user_id=nadia.id))
    if pm is not None:
        s.add(Seats(session_id=cur.id, campus_id=main.id, group_id=pm.id, seats=4))
    year = cur.starts_on.year
    people = [("Ahmed Raza", 1010, 82, 17), ("Hira Naveed", 985, 88, 16), ("Usman Tariq", 940, 79, 18), ("Fatima Asif", 1045, 74, 15),
              ("Bilal Haider", 900, 91, 14), ("Sana Javed", 870, 66, 13), ("Zain Abbas", 960, None, None), ("Areeba Khan", 1000, 25, 15)]
    for n, (name, matric, test, interview) in enumerate(people, 1):
        girl = name.split()[0] in ("Hira", "Fatima", "Sana", "Areeba")
        step = Step.TESTED if test is not None else Step.FORM
        s.add(Applicant(application_no=f"APP-{year}-{n:04d}", session_id=cur.id, class_id=fy.id, group_id=pm.id if pm else None, campus_id=main.id,
                        step=step, full_name=name, gender="F" if girl else "M", date_of_birth=date(year - 16, 1 + n % 12, 3 + n),
                        b_form=f"13101-{3000000 + n:07d}-{n % 10}", photo=_sample_photo(200 + n, girl), guardian_cnic=f"13101-{4000000 + n:07d}-{n % 10}",
                        father_name=FATHERS[n % len(FATHERS)], mobile=f"0312{4440000 + n:07d}", previous_school="Govt. High School No. 1",
                        previous_class="Class 10", matric_obtained=matric, matric_total=1100,
                        test_marks=Decimal(test) if test is not None else None, interview_marks=Decimal(interview) if interview is not None else None,
                        how_heard="Facebook" if n % 2 else "A relative"))
    s.add(Applicant(application_no=f"APP-{year}-{len(people) + 1:04d}", session_id=cur.id, class_id=(c1 or fy).id, campus_id=main.id, step=Step.INQUIRY,
                    full_name="Musa Kamran", mobile="03124449999", father_name="Kamran Shah", notes="Asked about the fee; will bring the B-Form."))
    await s.execute(text("INSERT INTO application_counters (year, last) VALUES (:y, :n) ON CONFLICT (year) DO UPDATE SET last = :n"),
                    {"y": year, "n": len(people) + 1})
    return f"{len(people) + 1} applicants"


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
        await s.flush()
        kids = await seed_students(s)
        await s.flush()
        apps = await seed_admissions(s)
        await s.commit()
    print(f"Sample data ready: {made} people.")
    print(f"Sample school: {school}.")
    print(f"Sample students: {kids}.")
    print(f"Sample admissions: {apps}.")
    print(f"Sample logins (password {PW} for all; the administrator keeps their own password):")
    for username, name, roles in PEOPLE:
        print(f"    {username:<14} {name} ({', '.join(Role.LABELS[r] for r in roles)})")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
