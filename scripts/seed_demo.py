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
    """Adds each part of the school that is missing (the school's details, campuses, the current session, the classes with
    their groups and subjects, this session's sections), so a demo where someone saved only the school's name still fills."""
    from sqlalchemy import func

    from app.students.router import today

    added: list[str] = []
    if await s.get(School, 1) is None:
        s.add(School(id=1, name="AMS School", short_name="AMS", registration_no="Sample-0001", board="BISE Abbottabad", address="Mansehra Road",
                     city="Abbottabad", phone="0992-000000", email="info@example.com", principal_name="Saima Akhtar"))
        added.append("school details")
    campuses = (await s.execute(select(Campus).order_by(Campus.position))).scalars().all()
    if not campuses:
        campuses = [Campus(name="Main Campus", address="Mansehra Road, Abbottabad", position=0), Campus(name="Girls Campus", address="Jinnahabad, Abbottabad", position=1)]
        s.add_all(campuses)
        added.append("2 campuses")
    session = (await s.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    if session is None:
        t = today()
        y = t.year if t.month >= 4 else t.year - 1                  # the school year runs April to March
        name = f"{y}-{(y + 1) % 100:02d}"
        session = (await s.execute(select(Session).where(Session.name == name))).scalar_one_or_none()
        if session is None:
            session = Session(name=name, starts_on=date(y, 4, 1), ends_on=date(y + 1, 3, 31), is_current=True)
            s.add(session)
        else:
            session.is_current = True
        added.append(f"session {name}")
    await s.flush()
    classes = (await s.execute(select(SchoolClass).order_by(SchoolClass.position))).scalars().all()
    if not classes:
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
        added.append(f"{len(classes)} classes with their subjects")
    await s.flush()
    if not (await s.execute(select(func.count()).select_from(Section).where(Section.session_id == session.id))).scalar_one():
        main, girls = campuses[0], campuses[1] if len(campuses) > 1 else campuses[0]
        for c in classes:
            groups = (await s.execute(select(ClassGroup).where(ClassGroup.class_id == c.id).order_by(ClassGroup.position))).scalars().all()
            if groups:
                for g in groups:
                    s.add(Section(session_id=session.id, campus_id=main.id, class_id=c.id, group_id=g.id, letter="A"))
                if girls.id != main.id:
                    s.add(Section(session_id=session.id, campus_id=girls.id, class_id=c.id, group_id=groups[0].id, letter="A"))
            else:
                for letter in ("A", "B"):
                    s.add(Section(session_id=session.id, campus_id=main.id, class_id=c.id, letter=letter))
                if girls.id != main.id:
                    s.add(Section(session_id=session.id, campus_id=girls.id, class_id=c.id, letter="A"))
        added.append(f"sections for {session.name}")
    return ("added " + ", ".join(added)) if added else "the school was already set up"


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


# ------------------------------------------------------------------ sample fees (Phase 2): setup, terms, a challan every month, payments
class Clock:
    """Runs the app's own fee and leaving code as if it were a given day (so challans, due dates, fines and receipts
    come out as they would have on that day)."""
    def __init__(self) -> None:
        import app.fees.challans as ch
        import app.fees.payments as pm
        import app.fees.router as fr
        import app.students.router as sr
        self.mods = [(ch, "school_today"), (pm, "school_today"), (fr, "school_today"), (sr, "today")]
        self.real = [getattr(m, n) for m, n in self.mods]

    def set(self, d: date) -> None:
        for m, n in self.mods:
            setattr(m, n, lambda d=d: d)

    def restore(self) -> None:
        for (m, n), f in zip(self.mods, self.real):
            setattr(m, n, f)


async def seed_fees(s) -> str:
    from datetime import timedelta

    from sqlalchemy import func

    from app.fees import challans as ch
    from app.fees import payments as pm
    from app.fees import service as fs
    from app.fees.models import Challan, FeeAmount, FeeHead, Kind, Method, StudentFee
    from app.students.models import Status, Student
    from app.students.router import today as real_today

    if (await s.execute(select(func.count()).select_from(FeeAmount))).scalar_one():
        return "fees were already set up"
    cur = (await s.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    if cur is None:
        return "no current session"
    accounts = (await s.execute(select(User).where(User.username == "EMP-0002"))).scalar_one()

    # the rules and the kinds of fee
    rules = await fs.settings_row(s)
    rules.due_day, rules.fine_per_day, rules.fine_cap, rules.sibling_percent, rules.staff_child_percent = 10, 50, 1000, 10, 50
    rules.bank_name, rules.bank_branch, rules.account_title, rules.account_no = "HBL", "Mansehra Road, Abbottabad", "AMS School", "0123-4567890-01"
    rules.challan_note = "Fee once paid is not refundable. Keep this copy until the end of the session."
    await s.flush()
    s.add(FeeHead(name="Computer lab charges", kind=Kind.MONTHS, months="4,10", position=10))
    await s.flush()
    heads = {h.name: h for h in (await s.execute(select(FeeHead))).scalars()}

    # the amounts: each class, each campus (the Girls Campus a little more)
    classes = (await s.execute(select(SchoolClass).order_by(SchoolClass.position))).scalars().all()
    campuses = (await s.execute(select(Campus).order_by(Campus.position))).scalars().all()
    for c in classes:
        tuition = 2500 + 250 * c.position
        admission = 5000 if c.stage == "EARLY" else 8000 if c.stage in ("PRIMARY", "MIDDLE") else 10000
        for k, cp in enumerate(campuses):
            more = 300 * k
            for head, amount in (("Tuition fee", tuition + more), ("Admission fee", admission), ("Annual charges", 2500 + 500 * (c.position > 10)),
                                 ("Exam charges", 1000), ("Computer lab charges", 0 if c.stage == "EARLY" else 1500)):
                if amount:
                    s.add(FeeAmount(session_id=cur.id, class_id=c.id, campus_id=cp.id, head_id=heads[head].id, amount=amount))
    await s.flush()

    # each student's own terms: transport for some, a few scholarships, the teacher's child, a fixed discount
    students = (await s.execute(select(Student).where(Student.status == Status.ACTIVE).order_by(Student.admission_no))).scalars().all()
    bilal = (await s.execute(select(User).where(User.username == "EMP-0004"))).scalar_one_or_none()
    for i, st in enumerate(students):
        t = StudentFee(student_id=st.id, transport=2500 if i % 6 == 0 else 0)
        if i in (5, 41):
            t.scholarship_percent, t.note = (50 if i == 5 else 25), "Scholarship: 1st position in the annual exam"
        if i == 17:
            t.fixed_discount, t.note = 1000, "Principal's approval: father's job loss"
        if bilal is not None and st.family_id and st.full_name.endswith("Bilal"):
            t.staff_child, t.note = True, "Father teaches here (Bilal Khan)"
        s.add(t)
    await s.flush()

    # a challan every month from the start of the session, and how each family pays
    clock = Clock()
    today = real_today()
    first = cur.starts_on.replace(day=1)
    months, d = [], first
    while d <= today.replace(day=1) and d <= cur.ends_on:
        months.append(d)
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    order = {st.id: i for i, st in enumerate(students)}
    made = paid = 0
    try:
        for m in months:
            clock.set(m)
            if m == first:                                   # ten students joined this month: their admission challan
                for st in students[::11]:
                    await ch.admission_challan(st.id, None, s, accounts)
            r = await ch.make(ch.MakeIn(month=m.strftime("%Y-%m")), None, s, accounts)
            made += r["made"]
            open_now = (await s.execute(select(Challan).where(Challan.month == m, Challan.status.in_(ch.LIVE)))).scalars().all()
            last = m == months[-1]
            for c in open_now:
                i = order.get(c.student_id, 0)
                kind = i % 10
                if kind == 9 and m >= months[-3]:
                    continue                                 # these families have not paid for the last three months
                if kind == 5 and last:
                    continue                                 # not paid yet this month
                day = c.due_on - timedelta(days=1 + i % 6) if kind < 7 else c.due_on + timedelta(days=4 + i % 9)
                if kind == 6 and last:
                    day = today                              # some came to the counter today
                day = max(day, c.issued_on)
                if day > today:
                    continue
                clock.set(day)
                fine = pm.fine_for(c, day)
                amount = c.balance // 2 if kind == 8 else c.balance              # part payments: half now, the rest moves on
                waive = "Paid at the bank on time; the stamp was late" if fine and i % 2 else ""
                body = pm.PayIn(challan_id=c.id, amount=amount, fine=0 if waive else fine, waive_reason=waive,
                                method=Method.BANK if i % 3 == 0 else Method.CASH, reference=f"SCR-{1000 + i}" if i % 3 == 0 else "", paid_on=day)
                await pm.pay(body, None, s, accounts)
                paid += 1
            await s.flush()
    finally:
        clock.restore()
    return f"{len(classes)} classes x {len(campuses)} campuses of fees, {made} monthly challans over {len(months)} months, {paid} payments"


async def seed_attendance(s) -> str:
    """Class teachers, the school's holidays, and a roll call for every section on every school day so far
    (today only some sections are taken, so 'not taken yet' shows too)."""
    import random

    from sqlalchemy import func, insert

    from app.attendance.models import Attendance, Holiday, RollCall
    from app.attendance.router import school_days
    from app.students.models import Status, Student
    from app.students.router import today as real_today

    if (await s.execute(select(func.count()).select_from(RollCall))).scalar_one():
        return "attendance was already there"
    cur = (await s.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    if cur is None:
        return "no current session"
    y = cur.starts_on.year
    for name, a, b in (("Labour Day", date(y, 5, 1), None), ("Eid ul Adha", date(y, 5, 27), date(y, 5, 29)), ("Summer vacation", date(y, 6, 1), date(y, 7, 31)),
                       ("Independence Day", date(y, 8, 14), None), ("Iqbal Day", date(y, 11, 9), None), ("Quaid-e-Azam Day", date(y, 12, 25), None),
                       ("Kashmir Day", date(y + 1, 2, 5), None), ("Pakistan Day", date(y + 1, 3, 23), None)):
        s.add(Holiday(name=name, starts_on=a, ends_on=b or a))
    await s.flush()
    teachers = {u.username: u for u in (await s.execute(select(User).where(User.username.in_(("EMP-0003", "EMP-0004"))))).scalars()}
    secs = (await s.execute(select(Section).join(SchoolClass, SchoolClass.id == Section.class_id).where(Section.session_id == cur.id)
                            .order_by(SchoolClass.position, Section.letter))).scalars().all()
    for i, sec in enumerate(secs):
        if i == 0 and "EMP-0003" in teachers:
            sec.class_teacher_id = teachers["EMP-0003"].id          # Nadia: Playgroup A
        elif i in (5, 9) and "EMP-0004" in teachers:
            sec.class_teacher_id = teachers["EMP-0004"].id          # Bilal: two sections
    today = real_today()
    days = await school_days(s, cur.starts_on, min(today, cur.ends_on))
    kids = (await s.execute(select(Student.id, Student.section_id).where(Student.status == Status.ACTIVE, Student.section_id.isnot(None)))).all()
    rnd = random.Random(26)
    away_often = {sid for sid, _ in kids[::17]}                    # a few students are away more often
    rows, calls = [], []
    for d in days:
        for sec in secs:
            if d == today and secs.index(sec) % 3 == 2:
                continue                                           # not taken yet today
            mine = [sid for sid, sec_id in kids if sec_id == sec.id]
            if not mine:
                continue
            calls.append({"section_id": sec.id, "on": d, "taken_by": sec.class_teacher_id})
            for sid in mine:
                x = rnd.random() * (0.45 if sid in away_often else 1)
                mark = "A" if x < 0.035 else "L" if x < 0.055 else "V" if x < 0.065 else "P"
                rows.append({"student_id": sid, "on": d, "section_id": sec.id, "mark": mark, "note": "Fever" if mark == "V" and rnd.random() < .5 else "",
                             "marked_by": sec.class_teacher_id})
    for k in range(0, len(calls), 2000):
        await s.execute(insert(RollCall), calls[k:k + 2000])
    for k in range(0, len(rows), 5000):
        await s.execute(insert(Attendance), rows[k:k + 5000])
    return f"8 holidays, 3 class teachers, {len(calls)} roll calls over {len(days)} school days"


async def seed_exams(s) -> str:
    """Subject teachers for the class teachers' sections; the First term published with every mark, the Mid term being marked."""
    import random
    from decimal import Decimal

    from sqlalchemy import func, insert

    from app.exams.models import Exam, ExamMark, ExamState, Paper, Remark, Teaching
    from app.exams.router import section_subjects
    from app.students.models import Status, Student

    if (await s.execute(select(func.count()).select_from(Exam))).scalar_one():
        return "exams were already there"
    cur = (await s.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    if cur is None:
        return "no current session"
    y = cur.starts_on.year
    secs = (await s.execute(select(Section).where(Section.session_id == cur.id))).scalars().all()
    for sec in secs:
        if sec.class_teacher_id:
            for sub in await section_subjects(s, sec):
                s.add(Teaching(section_id=sec.id, subject_id=sub.id, teacher_id=sec.class_teacher_id))
    classes = (await s.execute(select(SchoolClass).order_by(SchoolClass.position))).scalars().all()
    rnd = random.Random(7)
    ability = {}
    kids = (await s.execute(select(Student).where(Student.status == Status.ACTIVE, Student.section_id.isnot(None)))).scalars().all()
    for k in kids:
        ability[k.id] = rnd.uniform(0.38, 0.95)
    made = []
    for pos, (name, start, end, state, share) in enumerate((("First term", date(y, 10, 5), date(y, 10, 14), ExamState.PUBLISHED, 1.0),
                                                            ("Mid term", date(y, 12, 7), date(y, 12, 16), ExamState.MARKING, 0.6))):
        e = Exam(session_id=cur.id, name=name, starts_on=start, ends_on=end, state=state, position=pos + 1)
        s.add(e)
        await s.flush()
        papers = []
        for c in classes:
            for sub in (await s.execute(select(Subject).where(Subject.class_id == c.id))).scalars():
                p = Paper(exam_id=e.id, class_id=c.id, subject_id=sub.id, total_marks=sub.total_marks, pass_marks=sub.pass_marks)
                s.add(p)
                papers.append((p, sub))
        await s.flush()
        sec_of = {sec.id: sec for sec in secs}
        rows = []
        for k in kids:
            sec = sec_of.get(k.section_id)
            if sec is None:
                continue
            for p, sub in papers:
                if p.class_id != sec.class_id or (sub.group_id and sub.group_id != sec.group_id):
                    continue
                if rnd.random() > share:
                    continue                                      # the Mid term: not every paper is marked yet
                if rnd.random() < 0.015:
                    rows.append({"paper_id": p.id, "student_id": k.id, "marks": None, "absent": True}); continue
                v = max(0, min(p.total_marks, round(p.total_marks * (ability[k.id] + rnd.uniform(-0.12, 0.12)) * 2) / 2))
                rows.append({"paper_id": p.id, "student_id": k.id, "marks": Decimal(str(v)), "absent": False})
        for i in range(0, len(rows), 5000):
            await s.execute(insert(ExamMark), rows[i:i + 5000])
        made.append(f"{name} ({len(rows)} marks)")
        if state == ExamState.PUBLISHED:
            for k in kids[:: 3]:
                s.add(Remark(exam_id=e.id, student_id=k.id, text=rnd.choice(["Hard working and regular.", "Good progress; should read more at home.",
                                                                            "Very good result. Keep it up.", "Needs more practice in Mathematics."])))
    return "the " + " and the ".join(made) + "; subject teachers for the class teachers' sections"


async def seed_timetable(s) -> str:
    """The periods, every section's week, and a few days of diary in the class teachers' sections."""
    from datetime import time, timedelta

    from sqlalchemy import func

    from app.exams.models import Teaching
    from app.exams.router import section_subjects
    from app.timetable.models import DiaryEntry, Period, Slot
    from app.students.router import today as real_today

    if (await s.execute(select(func.count()).select_from(Period))).scalar_one():
        return "the timetable was already there"
    cur = (await s.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    if cur is None:
        return "no current session"
    times = [("1", 8, 0, 8, 40), ("2", 8, 40, 9, 20), ("3", 9, 20, 10, 0), ("Break", 10, 0, 10, 30), ("4", 10, 30, 11, 10), ("5", 11, 10, 11, 50), ("6", 11, 50, 12, 30), ("7", 12, 30, 13, 10)]
    periods = []
    for i, (n, h1, m1, h2, m2) in enumerate(times):
        p = Period(name=n, starts=time(h1, m1), ends=time(h2, m2), is_break=n == "Break", position=i)
        s.add(p)
        periods.append(p)
    await s.flush()
    lessons = [p for p in periods if not p.is_break]
    secs = (await s.execute(select(Section).where(Section.session_id == cur.id))).scalars().all()
    busy: set = set()
    n = 0
    for sec in secs:
        subs = await section_subjects(s, sec)
        if not subs:
            continue
        teach = {t.subject_id: t.teacher_id for t in (await s.execute(select(Teaching).where(Teaching.section_id == sec.id))).scalars()}
        for d in range(6):
            for k, p in enumerate(lessons):
                if d == 4 and k >= 5:
                    continue                                   # Friday: a shorter day
                sub = subs[(d * 3 + k) % len(subs)]
                t = teach.get(sub.id)
                if t and (t, d, p.id) in busy:
                    t = None
                if t:
                    busy.add((t, d, p.id))
                s.add(Slot(section_id=sec.id, weekday=d, period_id=p.id, subject_id=sub.id, teacher_id=t))
                n += 1
    today = real_today()
    notes = {"English": "Read the lesson again and learn the new words.", "Urdu": "Write the lesson's question answers in the notebook.",
             "Mathematics": "Exercise in the book: questions 1 to 5.", "General Science": "Draw the diagram and label it.",
             "Islamiyat": "Learn the dua by heart.", "Computer": "Revise the parts of a computer."}
    entries = 0
    for sec in secs:
        if not sec.class_teacher_id:
            continue
        subs = await section_subjects(s, sec)
        for back in range(0, 4):
            day = today - timedelta(days=back)
            if day.weekday() == 6:
                continue
            for sub in subs[:3]:
                s.add(DiaryEntry(section_id=sec.id, on=day, subject_id=sub.id, text=notes.get(sub.name, f"Revise today's {sub.name} lesson."), written_by=sec.class_teacher_id))
                entries += 1
    return f"{len(lessons)} periods and a break, {n} lessons a week, {entries} diary entries"


async def seed_staff(s) -> str:
    """Each sample staff member's record, two more teachers, three support staff without a sign-in, and the staff
    attendance of the session so far (a few absences, lates and leave)."""
    import random

    from sqlalchemy import func

    from app.attendance.router import school_days
    from app.staff.models import StaffDay, StaffProfile, StaffRegister
    from app.students.router import today as real_today

    if (await s.execute(select(func.count()).select_from(StaffProfile))).scalar_one():
        return "the staff were already there"
    cur = (await s.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    campuses = {c.name: c.id for c in (await s.execute(select(Campus))).scalars()}
    main_c, girls = next(iter(campuses.values()), None), next((v for k, v in campuses.items() if "Girls" in k), None)
    pw = hash_password(PW)
    more = [("EMP-0005", "Asma Riaz", [Role.TEACHER]), ("EMP-0006", "Kamran Ali", [Role.TEACHER]),
            ("EMP-0007", "Muhammad Akram", []), ("EMP-0008", "Shazia Bibi", []), ("EMP-0009", "Rashid Mehmood", [])]
    for code, name, roles in more:
        if (await s.execute(select(User).where(User.username == code))).scalar_one_or_none() is None:
            u = User(username=code, full_name=name, password_hash=pw if roles else hash_password(code + "-no-sign-in-" + str(random.random())),
                     must_change_password=False, is_active=True, token_version=1)
            u.roles = [UserRole(role=r) for r in roles]
            s.add(u)
    await s.flush()
    info = {
        "EMP-0001": ("Principal", "M.A. Education", "F", date(2018, 4, 1), main_c, 15),
        "EMP-0002": ("Accountant", "B.Com.", "M", date(2020, 6, 15), main_c, 10),
        "EMP-0003": ("Teacher", "M.Sc. Mathematics, B.Ed.", "F", date(2021, 3, 1), girls, 10),
        "EMP-0004": ("Teacher", "M.A. English", "M", date(2022, 8, 1), main_c, 10),
        "EMP-0005": ("Teacher", "B.S. Computer Science", "F", date(2023, 4, 1), girls, 10),
        "EMP-0006": ("Teacher", "M.Sc. Physics", "M", date(2026, 5, 2), main_c, 10),
        "EMP-0007": ("Guard", "", "M", date(2019, 1, 1), main_c, 8),
        "EMP-0008": ("Aya", "", "F", date(2020, 4, 1), girls, 8),
        "EMP-0009": ("Driver", "", "M", date(2021, 9, 1), main_c, 8),
    }
    users = {u.username: u for u in (await s.execute(select(User).where(User.username.in_(list(info))))).scalars()}
    for i, (code, (des, qual, g, joined, campus, quota)) in enumerate(info.items()):
        u = users.get(code)
        if u is None:
            continue
        s.add(StaffProfile(user_id=u.id, designation=des, qualification=qual, gender=g, joined_on=joined, campus_id=campus, leave_quota=quota,
                           mobile=f"0321{5550001 + i:07d}", cnic=f"1310{i + 1}-{2345670 + i:07d}-{(i * 3) % 10}", address="Abbottabad",
                           signs_in=bool(next((r for c, n, r in PEOPLE + more if c == code), []))))
    if cur is None:
        return f"{len(users)} staff records"
    today = real_today()
    days = [d for d in await school_days(s, cur.starts_on, today)]
    rnd = random.Random(7)
    marked = 0
    for d in days:
        if d == today:
            continue                                      # today's staff attendance is left for the visitor to take
        s.add(StaffRegister(on=d))
        for code, u in users.items():
            joined = info[code][3]
            if d < joined:
                continue
            x = rnd.random()
            m = "A" if x < 0.015 else "L" if x < 0.05 else "V" if x < 0.075 else None
            if m:
                s.add(StaffDay(user_id=u.id, on=d, mark=m, note="Sick" if m == "V" and rnd.random() < 0.5 else ""))
                marked += 1
    return f"{len(users)} staff ({sum(1 for c in info if not next((r for cc, n, r in PEOPLE + more if cc == c), []))} without a sign-in), {len(days) - 1} days of staff attendance, {marked} absences, lates or leave"


async def seed_payroll(s) -> str:
    """Everyone's salary, an advance, and the session's months before this one made final and paid (this month is left
    for the visitor to make)."""
    from datetime import datetime, timezone

    from sqlalchemy import func

    from app.payroll.models import Advance, Allowance, PayBy, PayRun, PaySlip, RunState, SalaryTerms
    from app.payroll.service import build
    from app.students.router import today as real_today

    if (await s.execute(select(func.count()).select_from(SalaryTerms))).scalar_one():
        return "salaries were already there"
    pay = {"EMP-0001": (95000, [("House rent", 20000), ("Conveyance", 5000), ("Medical", 4000)], 6500, PayBy.BANK),
           "EMP-0002": (55000, [("House rent", 10000), ("Conveyance", 3000)], 1200, PayBy.BANK),
           "EMP-0003": (42000, [("House rent", 8000), ("Conveyance", 3000)], 0, PayBy.BANK),
           "EMP-0004": (40000, [("House rent", 8000), ("Conveyance", 3000)], 0, PayBy.CASH),
           "EMP-0005": (38000, [("House rent", 7000), ("Conveyance", 2500)], 0, PayBy.BANK),
           "EMP-0006": (45000, [("House rent", 8000), ("Conveyance", 3000)], 0, PayBy.CASH),
           "EMP-0007": (32000, [("Night duty", 3000)], 0, PayBy.CASH),
           "EMP-0008": (30000, [], 0, PayBy.CASH),
           "EMP-0009": (34000, [("Fuel", 2000)], 0, PayBy.CASH)}
    users = {u.username: u for u in (await s.execute(select(User).where(User.username.in_(list(pay))))).scalars()}
    for i, (code, (basic, allow, tax, by)) in enumerate(pay.items()):
        u = users.get(code)
        if u is None:
            continue
        s.add(SalaryTerms(user_id=u.id, basic=basic, tax=tax, fund_name="EOBI", fund_percent=False, fund_value=370 if basic < 60000 else 0,
                          pay_by=by, bank_account=f"HBL 0{1234 + i}-{7654321 + i}" if by == PayBy.BANK else ""))
        for j, (n, amt) in enumerate(allow):
            s.add(Allowance(user_id=u.id, name=n, amount=amt, position=j))
    if "EMP-0007" in users:
        s.add(Advance(user_id=users["EMP-0007"].id, amount=20000, instalment=5000, given_on=date(2026, 9, 10), note="Family wedding"))
    await s.flush()
    cur = (await s.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    today = real_today()
    if cur is None:
        return f"{len(users)} salaries"
    y, m, runs = cur.starts_on.year, cur.starts_on.month, 0
    while (y, m) < (today.year, today.month):
        r = PayRun(month=f"{y}-{m:02d}", state=RunState.DRAFT)
        s.add(r)
        await s.flush()
        await build(s, r)
        await s.flush()
        r.state, r.final_at = RunState.FINAL, datetime.now(timezone.utc)
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)

        for slip in (await s.execute(select(PaySlip).where(PaySlip.run_id == r.id))).scalars():
            slip.paid_on = date(ny, nm, 1)
        await s.flush()
        runs += 1
        y, m = ny, nm
    return f"{len(users)} salaries, 1 advance, {runs} months paid"


async def seed_messages(s) -> str:
    """A few notices from the school, today's absences told to the families, and fee reminders to the late ones."""
    from sqlalchemy import func

    from app.attendance.models import Attendance
    from app.messages import router as mr
    from app.messages import service as ms
    from app.messages.models import Kind, Notice, To
    from app.students.models import Student
    from app.students.router import today as real_today

    if (await s.execute(select(func.count()).select_from(Notice))).scalar_one():
        return "notices were already there"
    admin = (await s.execute(select(User).join(UserRole, UserRole.user_id == User.id).where(UserRole.role == Role.ADMIN).limit(1))).scalar_one_or_none()
    principal = (await s.execute(select(User).where(User.username == "EMP-0001"))).scalar_one_or_none()
    by = principal or admin
    first = (await s.execute(select(Section).join(SchoolClass, SchoolClass.id == Section.class_id).order_by(SchoolClass.position, Section.letter).limit(1))).scalar_one_or_none()
    campus = (await s.execute(select(Campus).order_by(Campus.position).limit(1))).scalar_one_or_none()
    notes = [(To.SCHOOL, None, True, "Fees are due by the 10th", "Each month's fee challan is due by the 10th. After that a late fine of Rs 50 a day is added. You can print the challan from your home page and pay at HBL."),
             (To.SCHOOL, None, True, "Annual sports day on 15 January", "Parents are welcome. Students come in their house colours. The programme starts at 9:00 AM on the main ground.")]
    if first is not None:
        notes.append((To.SECTION, first.id, False, "Parent-teacher meeting on Saturday", "Please come on Saturday between 9 and 12 to meet the class teacher and see your child's notebooks."))
    if campus is not None:
        notes.append((To.CAMPUS, campus.id, False, "Change in school timings", f"From Monday, {campus.name} starts at 8:30 AM and closes at 1:30 PM for the winter months."))
    for audience, target, staff, title, body in notes:
        await ms.send(s, Notice(kind=Kind.NOTICE, title=title, body=body, audience=audience, target_id=target, to_parents=True, to_staff=staff, created_by=by.id if by else None))
    today = real_today()
    gone = (await s.execute(select(Student).join(Attendance, Attendance.student_id == Student.id).where(Attendance.on == today, Attendance.mark == "A"))).scalars().all()
    await ms.absence_notices(s, list(gone), today)
    reminded = 0
    accounts = (await s.execute(select(User).where(User.username == "EMP-0002"))).scalar_one_or_none()
    if accounts is not None:
        reminded = (await mr.fee_reminders(mr.RemindIn(), None, s, accounts))["families"]
    return f"{len(notes)} notices, {len(gone)} absent today told, fee reminders to {reminded} families"


async def seed_leaving(s) -> str:
    """A few students who left (with their certificates) and one struck off, so those screens have something in them."""
    from sqlalchemy import func

    from app.students import leaving as lv
    from app.students.models import Certificate, Status, Student
    from app.students.router import today as real_today

    if (await s.execute(select(func.count()).select_from(Certificate))).scalar_one():
        return "certificates were already there"
    admin = (await s.execute(select(User).join(UserRole, UserRole.user_id == User.id).where(UserRole.role.in_((Role.ADMIN, Role.PRINCIPAL))).limit(1))).scalar_one()
    kids = (await s.execute(select(Student).where(Student.status == Status.ACTIVE).order_by(Student.admission_no.desc()).limit(6))).scalars().all()
    if len(kids) < 4:
        return "not enough students"
    clock = Clock()
    day = real_today() - __import__("datetime").timedelta(days=20)
    clock.set(day)
    try:
        await lv.leave(kids[0].id, lv.LeaveIn(status=Status.LEFT, on=day, reason="Family moved to Islamabad", conduct="Good", last_exam="First term 2026, 81%"), None, s, admin)
        await lv.issue(kids[0].id, lv.CertIn(kind="SLC", conduct="Good"), None, s, admin)
        await lv.issue(kids[0].id, lv.CertIn(kind="CC", conduct="Good"), None, s, admin)
        await lv.leave(kids[1].id, lv.LeaveIn(status=Status.LEFT, on=day, reason="Admission in a boarding school", conduct="Very good", last_exam="First term 2026, 74%"), None, s, admin)
        await lv.leave(kids[2].id, lv.LeaveIn(status=Status.STRUCK_OFF, on=day, reason="Absent for more than a month"), None, s, admin)
        await lv.issue(kids[3].id, lv.CertIn(kind="CC", conduct="Excellent"), None, s, admin)
    finally:
        clock.restore()
    return "2 left (one with a School Leaving and a Character Certificate), 1 struck off, 1 Character Certificate"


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
        await s.flush()
        fees = await seed_fees(s)
        await s.flush()
        att = await seed_attendance(s)
        await s.flush()
        exams = await seed_exams(s)
        await s.flush()
        tt = await seed_timetable(s)
        await s.flush()
        staff = await seed_staff(s)
        await s.flush()
        payroll = await seed_payroll(s)
        await s.flush()
        msgs = await seed_messages(s)
        await s.flush()
        left = await seed_leaving(s)
        await s.commit()
    print(f"Sample data ready: {made} people.")
    print(f"Sample school: {school}.")
    print(f"Sample students: {kids}.")
    print(f"Sample admissions: {apps}.")
    print(f"Sample leaving: {left}.")
    print(f"Sample fees: {fees}.")
    print(f"Sample attendance: {att}.")
    print(f"Sample exams: {exams}.")
    print(f"Sample timetable: {tt}.")
    print(f"Sample staff: {staff}.")
    print(f"Sample payroll: {payroll}.")
    print(f"Sample messages: {msgs}.")
    print(f"Sample logins (password {PW} for all; the administrator keeps their own password):")
    for username, name, roles in PEOPLE:
        print(f"    {username:<14} {name} ({', '.join(Role.LABELS[r] for r in roles)})")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
