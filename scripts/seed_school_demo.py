"""Fill a DEMO school (or a local sandbox) with sample data so every school screen can be clicked through:
the current session (April to March), Playgroup to Class 10 (Science) with section A, eight teachers as class and
subject teachers, an accounts officer, four students a class with their parents (some are brothers and sisters), two
weeks of roll call, the 1st Term marked and its report cards published, the Mid-Term open for marks, each class's fees,
a van route and this month's fee vouchers. Everything is made through the same API the screens use.

    python scripts/seed_school_demo.py

Runs only where APP_ENV is not production, or on a demo site (DEMO_SITE=true). School mode must be on (SCHOOL_MODE=1).
It never changes the administrator's password: it works through a temporary account that is switched off at the end.
Sample logins (password Demo@12345 for all) are printed at the end. NEVER run against a real school.
"""
from __future__ import annotations

import asyncio
import random
import secrets
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.auth.models import Role, User, UserRole
from app.auth.permissions import Roles
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.security import hash_password
from app.employees.models import JobRole
from app.main import app
from app.programs.models import Program

PW = "Demo@12345"
BOT = "demo_seed"
S = "/api/v1/school"
DEMO_URL = "https://demo"        # a secure sign-in cookie is only sent back over https; nothing leaves this process
GROUPS = ["PRE", "PRIMARY", "MIDDLE", "MATRIC_SCI"]
PER_CLASS = 4
TEACHERS = [("Ayesha", "Khan", "Female"), ("Bilal", "Ahmed", "Male"), ("Sana", "Malik", "Female"), ("Imran", "Qureshi", "Male"),
            ("Rabia", "Javed", "Female"), ("Kashif", "Mehmood", "Male"), ("Nadia", "Hussain", "Female"), ("Tariq", "Aziz", "Male")]
FIRST_M = ["Ali", "Hamza", "Omar", "Hassan", "Saad", "Taha", "Usman", "Danish", "Fahad", "Zain", "Ahmad", "Bilal", "Abdullah"]
FIRST_F = ["Fatima", "Zainab", "Maryam", "Aiman", "Noor", "Iqra", "Hira", "Amna", "Laiba", "Mahnoor", "Areeba", "Eman", "Hafsa"]
LAST = ["Shah", "Butt", "Chaudhry", "Qureshi", "Mirza", "Sheikh", "Javed", "Aslam", "Nawaz", "Iqbal", "Abbasi", "Khan", "Raza"]
REMARKS = ["A hard-working and polite student.", "Doing well; should read more at home.", "Bright and helpful in class.",
           "Needs to be more regular with homework.", "Neat work and good handwriting.", "Takes part well in class activities."]
FEES = {"PRE_SCHOOL": 3500, "PRIMARY": 4500, "MIDDLE": 5500, "MATRIC": 6500}   # monthly tuition by stage (Rs)


def _session(today: date) -> tuple[str, date, date]:
    y = today.year if today.month >= 4 else today.year - 1
    return f"{y}-{str(y + 1)[2:]}", date(y, 4, 1), date(y + 1, 3, 31)


def _ok(r, what: str) -> bool:
    if r.status_code in (200, 201):
        return True
    print(f"  !! {what}: {r.status_code} {r.text[:200]}")
    return False


def _school_days(today: date, n: int) -> list[date]:
    days, d = [], today - timedelta(days=1)
    while len(days) < n:
        if d.weekday() < 5:              # Monday to Friday
            days.append(d)
        d -= timedelta(days=1)
    return sorted(days)


async def _bot_account() -> str:
    """A temporary administrator for this script only, so the real administrator's password is never touched."""
    pw = secrets.token_urlsafe(18) + "Aa1!"
    async with AsyncSessionLocal() as s:
        role = (await s.execute(select(Role).where(Role.code == Roles.ADMIN))).scalar_one()
        bot = (await s.execute(select(User).where(User.username == BOT))).scalar_one_or_none()
        if bot is None:
            bot = User(username=BOT, password_hash=hash_password(pw), must_change_password=False, is_active=True)
            s.add(bot)
            await s.flush()
            s.add(UserRole(user_id=bot.id, role_id=role.id))
        else:
            bot.password_hash, bot.is_active, bot.must_change_password = hash_password(pw), True, False
        for code, title, role_code in [("TCHR", "Teacher", Roles.TEACHER), ("ACCT", "Accounts Officer", Roles.ACCOUNTS_OFFICER)]:
            if (await s.execute(select(JobRole).where(JobRole.code == code))).scalar_one_or_none() is None:
                s.add(JobRole(code=code, title=title, default_role_code=role_code))
        await s.commit()
    return pw


async def _demo_passwords(usernames: list[str]) -> None:
    """Sample logins share one known password and skip the first-login change, so visitors can try each portal."""
    async with AsyncSessionLocal() as s:
        for u in (await s.execute(select(User).where(User.username.in_(usernames)))).scalars():
            u.password_hash, u.must_change_password, u.temp_password = hash_password(PW), False, None
        await s.commit()


async def _switch_off_bot() -> None:
    async with AsyncSessionLocal() as s:
        bot = (await s.execute(select(User).where(User.username == BOT))).scalar_one_or_none()
        if bot is not None:
            bot.is_active = False
            bot.password_hash = hash_password(secrets.token_urlsafe(32))
            await s.commit()


async def _fill_marks(c, exam_id: str, subjects: list[dict], ability: dict[str, int], rng: random.Random) -> None:
    for sub in subjects:
        r = await c.get(f"{S}/exams/{exam_id}/marks/{sub['offering_id']}")
        if not _ok(r, f"marks sheet {sub['title']}"):
            continue
        sheet = r.json()
        entries = []
        for row in sheet["students"]:
            if rng.random() < 0.02:
                entries.append({"student_id": row["student_id"], "absent": True, "marks": None})
                continue
            pct = max(20, min(99, ability.get(row["student_id"], 70) + rng.randint(-12, 12)))
            entries.append({"student_id": row["student_id"], "absent": False, "marks": round(sheet["total_marks"] * pct / 100)})
        _ok(await c.put(f"{S}/exams/{exam_id}/marks/{sub['offering_id']}", json={"entries": entries}), f"marks {sub['title']}")


async def main() -> None:
    if settings.app_env == "production" and not settings.demo_site:
        raise SystemExit("Refusing to add sample data to a real school (APP_ENV=production and DEMO_SITE is not true).")
    if not int(settings.school_mode or 0):
        raise SystemExit("School mode is off (SCHOOL_MODE=1 is needed).")
    async with AsyncSessionLocal() as s:
        if (await s.execute(select(Program).where(Program.code == "C1"))).scalar_one_or_none():
            raise SystemExit("Sample data is already here.")
    settings.two_factor_required_for_admins = 0     # this script's own temporary account signs in inside this process only
    rng = random.Random(2026)
    today = date.today()
    label, start, end = _session(today)
    bot_pw = await _bot_account()
    logins: list[tuple[str, str]] = []
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url=DEMO_URL) as c:
            r = await c.post("/api/v1/auth/login", json={"username": BOT, "password": bot_pw})
            assert r.status_code == 200, r.text
            async with AsyncSessionLocal() as s:
                jobs = {j.code: str(j.id) for j in (await s.execute(select(JobRole))).scalars()}

            print("Session", label, "- classes, subjects and sections")
            r = await c.post(f"{S}/setup", json={"term_label": label, "start_date": str(start), "end_date": str(end),
                                                 "groups": GROUPS, "sections": ["A"]})
            if not _ok(r, "setup"):
                raise SystemExit(1)
            classes = (await c.get(f"{S}/overview", params={"session_label": label})).json()["classes"]

            print("Teachers and office")
            staff = []
            for i, (first, last, gender) in enumerate(TEACHERS):
                r = await c.post("/api/v1/employees", json={
                    "first_name": first, "last_name": last, "date_of_birth": f"198{i}-0{1 + i}-15", "gender": gender,
                    "cnic": f"61101-50000{i:02d}-{i % 10}", "contact_no": f"0300555{i:04d}", "hire_date": f"{start.year - 1 - i % 3}-04-01",
                    "job_role_id": jobs["TCHR"], "base_salary": 45000 + i * 2500, "password": "FirstPass#12345"})
                if _ok(r, f"teacher {first}"):
                    staff.append((r.json()["username"], f"teacher ({first} {last})"))
            r = await c.post("/api/v1/employees", json={
                "first_name": "Usman", "last_name": "Tariq", "date_of_birth": "1988-05-05", "gender": "Male", "cnic": "61101-5000099-9",
                "contact_no": "03005559999", "hire_date": f"{start.year - 2}-04-01", "job_role_id": jobs["ACCT"], "base_salary": 50000,
                "password": "FirstPass#12345"})
            if _ok(r, "accounts officer"):
                staff.append((r.json()["username"], "accounts officer (Usman Tariq)"))
            teachers = [t["id"] for t in (await c.get(f"{S}/teachers")).json()]

            print("Class teachers and subject teachers")
            sections = []
            for n, cls in enumerate(classes):
                sec = cls["sections"][0]["id"]
                _ok(await c.patch(f"{S}/sections/{sec}", json={"class_teacher_id": teachers[n % len(teachers)], "room": f"Room {n + 1}"}),
                    f"class teacher {cls['code']}")
                detail = (await c.get(f"{S}/sections/{sec}")).json()
                pick = {sub["course_id"]: teachers[(n + k) % len(teachers)] for k, sub in enumerate(detail["subjects"])}
                _ok(await c.put(f"{S}/sections/{sec}/teachers", json={"teachers": pick}), f"subject teachers {cls['code']}")
                sections.append((cls, sec))

            print("Students and parents")
            ability: dict[str, int] = {}
            students, parents = [], []
            k = 0
            for cls, sec in sections:
                ids = []
                for j in range(PER_CLASS):
                    female = (k + j) % 2 == 1
                    first = (FIRST_F if female else FIRST_M)[k % 13]
                    family = k % 30 if k % 7 else (k - 9) % 30       # every 7th child is a brother or sister of an older one
                    born = date(today.year - 3 - cls["level"] if "level" in cls else today.year - 8, 1 + k % 12, 1 + k % 27)
                    r = await c.post("/api/v1/students", json={
                        "first_name": first, "last_name": LAST[family % 13], "date_of_birth": str(born), "gender": "Female" if female else "Male",
                        "cnic": f"61101-60{k:05d}-{k % 10}", "contact_no": f"0301{k:07d}", "religion": "Islam", "nationality": "Pakistani",
                        "marital_status": "Single", "guardian_name": f"{FIRST_M[family % 13]} {LAST[family % 13]}",
                        "guardian_cnic": f"61101-70{family:05d}-{family % 10}", "relation_with_guardian": "Father",
                        "emergency_contact_no": f"0302{family:07d}", "present_address": f"House {k + 1}, Street {1 + k % 9}, Abbottabad",
                        "province": "Khyber Pakhtunkhwa", "district": "Abbottabad", "city": "Abbottabad", "admission_session": label})
                    k += 1
                    if not _ok(r, f"student {first}"):
                        continue
                    sid = r.json()["id"]
                    ids.append(sid)
                    ability[sid] = rng.randint(45, 92)
                    students.append((r.json()["username"], f"student, {cls['name']}"))
                if ids:
                    r = await c.post(f"{S}/sections/{sec}/students", json={"student_ids": ids})
                    _ok(r, f"place in {cls['name']}")
                    for sid in ids[:2]:                           # parents' logins for two children a class
                        r = await c.post(f"/api/v1/parents/students/{sid}")
                        if r.status_code in (200, 201) and r.json().get("username"):
                            u = r.json()["username"]
                            if u not in [p for p, _ in parents]:
                                parents.append((u, f"parent, {cls['name']}"))

            print("Roll call for the last two weeks")
            statuses = ["PRESENT"] * 17 + ["ABSENT", "LATE", "LEAVE"]
            for day in _school_days(today, 10):
                if day < start:
                    continue
                for _cls, sec in sections:
                    sheet = (await c.get(f"{S}/roll-call/sections/{sec}", params={"day": str(day)})).json()
                    rows = sheet.get("students", [])
                    entries = [{"student_id": row["student_id"], "status": rng.choice(statuses)} for row in rows]
                    if entries:
                        r = await c.put(f"{S}/roll-call/sections/{sec}", json={"day": str(day), "entries": entries})
                        if r.status_code == 422 and "LEAVE" in r.text:      # an older status list: no LEAVE
                            for e in entries:
                                e["status"] = "PRESENT" if e["status"] == "LEAVE" else e["status"]
                            r = await c.put(f"{S}/roll-call/sections/{sec}", json={"day": str(day), "entries": entries})
                        _ok(r, f"roll call {day}")

            print("1st Term: marks, remarks and report cards")
            r = await c.post(f"{S}/exams", json={"kind": "FIRST_TERM"})
            if _ok(r, "1st Term"):
                exam = r.json()["id"]
                for cls, sec in sections:
                    detail = (await c.get(f"{S}/sections/{sec}")).json()
                    await _fill_marks(c, exam, detail["subjects"], ability, rng)
                    notes = (await c.get(f"{S}/exams/{exam}/remarks/{sec}")).json()
                    skill_ids = [str(s["id"]) for s in notes["skills"]]
                    entries = [{"student_id": row["student_id"], "remarks": rng.choice(REMARKS),
                                "skills": {s: rng.choice("AABBC") for s in skill_ids}} for row in notes["students"]]
                    if entries:
                        _ok(await c.put(f"{S}/exams/{exam}/remarks/{sec}", json={"entries": entries}), f"remarks {cls['name']}")
                    _ok(await c.post(f"{S}/exams/{exam}/classes/{cls['id']}/publish"), f"publish {cls['name']}")
            r = await c.post(f"{S}/exams", json={"kind": "MID_TERM"})
            if _ok(r, "Mid-Term"):
                _ok(await c.post(f"{S}/exams/{r.json()['id']}/marks-open", json={"marks_open": True}), "Mid-Term marks open")

            print("Fees, a van route and this month's vouchers")
            plans = [{"program_id": cls["id"], "monthly_tuition": FEES.get(cls.get("stage", ""), 5000), "admission_fee": 5000,
                      "annual_charges": 6000} for cls, _ in sections]
            _ok(await c.put(f"{S}/fees/plans", json={"plans": plans}), "fee plans")
            r = await c.post(f"{S}/fees/routes", json={"name": "Route 1 - Mandian / Supply", "monthly_fee": 2500})
            if _ok(r, "van route"):
                riders = [p["id"] for p in (await c.get(f"{S}/sections/{sections[4][1]}")).json()["students"]][:3] if len(sections) > 4 else []
                if riders:
                    _ok(await c.post(f"{S}/fees/routes/{r.json()['id']}/students",
                                     json={"student_ids": riders, "from_month": str(today.replace(day=1))}), "van riders")
            _ok(await c.post(f"{S}/fees/month", json={"month": str(today.replace(day=1))}), "this month's vouchers")

        await _demo_passwords([u for u, _ in staff + students + parents])
        logins = staff + students[:: PER_CLASS] + parents[:4]
    finally:
        await _switch_off_bot()

    print(f"\nSample data ready: {len(students)} students, {len(staff)} staff, {len(parents)} parents.")
    print("Sample logins (password " + PW + " for all; the administrator keeps their own password):")
    for username, who in logins:
        print(f"    {username:<22} {who}")


if __name__ == "__main__":
    asyncio.run(main())
