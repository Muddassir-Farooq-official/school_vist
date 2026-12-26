"""Uploading a school's existing students from a spreadsheet (Phase 1c). Owner's decisions (December 2026):
- every row is checked before anything is saved: one wrong row and nothing is saved, and the wrong rows are listed
- the school's old admission numbers are kept (new admissions continue in the 2026-001 style)
- B-Form and the father's / guardian's CNIC are still required; the photo is not (added later; the list shows who has none)
- brothers and sisters become one family by the CNIC (also with a family already here)
- parents' sign-ins are made at once, with a printable list (one page per class) of usernames and first passwords
"""
from __future__ import annotations

import csv
import io
import re
import uuid
from datetime import date, datetime

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.auth.models import Role, User
from app.core.db import get_db
from app.core.errors import ValidationFailed
from app.school.models import Campus, ClassGroup, School, SchoolClass, Section, Session
from app.students import service as sv
from app.students.models import BLOOD_GROUPS, RELATIONS, Family, Status, Student
from app.students.router import _label, staff, today

router = APIRouter(prefix="/api/v1/students/upload", tags=["students"])
MAX_ROWS = 3000
MAX_BYTES = 5 * 1024 * 1024

# (heading in the template, key, required)
COLUMNS = [
    ("Admission no.", "admission_no", True), ("Full name", "full_name", True), ("Gender (M/F)", "gender", True),
    ("Date of birth", "date_of_birth", True), ("B-Form", "b_form", True), ("Father's name", "father_name", True),
    ("Father's / guardian's CNIC", "guardian_cnic", True), ("Mobile", "mobile", True), ("Campus", "campus", False),
    ("Class", "class", True), ("Group", "group", False), ("Section", "section", True), ("Roll no.", "roll_no", False),
    ("Date of admission", "admitted_on", False), ("Guardian is the student's", "guardian_relation", False), ("Guardian's name", "guardian_name", False),
    ("Mother's name", "mother_name", False), ("Mother's CNIC", "mother_cnic", False), ("Second contact number", "mobile2", False),
    ("Home address", "address", False), ("Religion", "religion", False), ("Nationality", "nationality", False), ("Blood group", "blood_group", False),
    ("Medical notes", "medical_notes", False), ("Previous school", "previous_school", False),
]
EXAMPLE = ["1456", "Ali Raza", "M", "04/05/2017", "17301-1234567-1", "Raza Khan", "17301-7654321-3", "0300-1234567", "Main Campus", "Class 3", "", "A", "7",
           "01/04/2023", "Father", "", "Amina Bibi", "", "", "House 4, Jinnahabad", "Islam", "Pakistani", "B+", "", ""]


def _key(heading: str) -> str:
    return re.sub(r"[^a-z]", "", heading.lower())


HEAD_TO_KEY = {_key(h): k for h, k, _ in COLUMNS}


@router.get("/template", summary="The spreadsheet to fill: Excel (xlsx) or CSV, with one example row")
async def template(format: str = "xlsx", user: User = Depends(staff)) -> Response:
    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow([h for h, _, _ in COLUMNS])
        w.writerow(EXAMPLE)
        return Response(buf.getvalue().encode("utf-8-sig"), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="students-upload.csv"'})
    from openpyxl import Workbook  # type: ignore[import-untyped]
    from openpyxl.styles import Font, PatternFill  # type: ignore[import-untyped]

    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Students"
    ws.append([h for h, _, _ in COLUMNS])
    ws.append(EXAMPLE)
    for i, (h, _, req) in enumerate(COLUMNS, 1):
        c = ws.cell(row=1, column=i)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="13255A" if req else "64748B")
        ws.column_dimensions[c.column_letter].width = max(14, len(h) + 2)
        ws.cell(row=2, column=i).number_format = "@"                # text, so CNICs and numbers keep their dashes and zeros
    ws.freeze_panes = "A2"
    notes = wb.create_sheet("How to fill")
    for line in ("Dark blue columns are required; grey ones are optional. Delete the example row (row 2) first.",
                 "Dates: day/month/year, e.g. 04/05/2017. Gender: M or F.",
                 "Campus: as named in School setup (may be left empty when the school has one campus).",
                 "Class, group and section: as in School setup for the current session, e.g. Class 9, Science, A.",
                 "Roll no.: leave empty to give them in the order of the rows.",
                 "Brothers and sisters: give them the same father's / guardian's CNIC; they become one family.",
                 "Photos are not part of the sheet: add them later on each student's page.",
                 "Nothing is saved until every row is right: the upload lists the rows to fix."):
        notes.append([line])
    notes.column_dimensions["A"].width = 110
    out = io.BytesIO()
    wb.save(out)
    return Response(out.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="students-upload.xlsx"'})


# ------------------------------------------------------------------ reading the file
def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _rows(name: str, data: bytes) -> list[dict]:
    if len(data) > MAX_BYTES:
        raise ValidationFailed("The file is too large (at most 5 MB).")
    if name.lower().endswith(".csv"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252")
        table = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text))]
    elif name.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook  # type: ignore[import-untyped]

        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception:
            raise ValidationFailed("That file could not be read as an Excel workbook.") from None
        ws = wb["Students"] if "Students" in wb.sheetnames else wb.worksheets[0]
        table = [[_cell(c) for c in r] for r in ws.iter_rows(values_only=True)]
    else:
        raise ValidationFailed("Upload the Excel (.xlsx) or CSV file made from the template.")
    while table and not any(table[0]):
        table.pop(0)
    if not table:
        raise ValidationFailed("The file is empty.")
    heads = [HEAD_TO_KEY.get(_key(h)) for h in table[0]]
    missing = [h for h, k, req in COLUMNS if req and k not in heads]
    if missing:
        raise ValidationFailed("These columns are missing from the first row: " + ", ".join(missing) + ". Use the template.")
    out = []
    for n, r in enumerate(table[1:], 2):
        if not any(r):
            continue
        out.append({"_row": n, **{k: (r[i] if i < len(r) else "") for i, k in enumerate(heads) if k}})
    if len(out) > MAX_ROWS:
        raise ValidationFailed(f"At most {MAX_ROWS} students in one upload: split the file.")
    if not out:
        raise ValidationFailed("There are no students in the file (only the first row).")
    return out


def _date(v: str, what: str) -> date:
    v = v.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(v, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"{what} '{v}' is not a date like 04/05/2017")


# ------------------------------------------------------------------ checking every row
async def _check(db: AsyncSession, user: User, rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Every row checked against the school and each other. Returns (good rows, problems)."""
    cur = (await db.execute(select(Session).where(Session.is_current))).scalar_one_or_none()
    if cur is None:
        raise ValidationFailed("There is no current session yet (School setup).")
    campuses = (await db.execute(select(Campus))).scalars().all()
    scope = sv.campus_scope(user)
    sections = (await db.execute(select(Section, SchoolClass, ClassGroup).join(SchoolClass, SchoolClass.id == Section.class_id)
                                 .outerjoin(ClassGroup, ClassGroup.id == Section.group_id).where(Section.session_id == cur.id))).all()
    place = {(sec.campus_id, c.name.lower(), (g.name.lower() if g else ""), sec.letter): (sec, c, g) for sec, c, g in sections}
    taken_adm = set((await db.execute(select(Student.admission_no))).scalars())
    taken_bform = dict((await db.execute(select(Student.b_form, Student.admission_no))).all())
    roll_taken = {(sid, r) for sid, r in (await db.execute(select(Student.section_id, Student.roll_no).where(Student.status == Status.ACTIVE))).all() if r}
    families = {f.guardian_cnic: f for f in (await db.execute(select(Family))).scalars()}
    seen_adm: dict[str, int] = {}
    seen_bform: dict[str, int] = {}
    seen_roll: dict[tuple, int] = {}
    seen_family: dict[str, dict] = {}
    good, problems = [], []
    for r in rows:
        errs: list[str] = []

        def need(k: str, what: str) -> str:
            v = sv.clean(r.get(k, ""))
            if not v:
                errs.append(f"{what} is empty")
            return v

        adm = need("admission_no", "Admission no.").upper()
        if adm and (len(adm) > 20 or not re.fullmatch(r"[A-Z0-9][A-Z0-9/\-.]*", adm)):
            errs.append(f"Admission no. '{adm}' may use letters, digits and / - . only (at most 20)")
        elif adm in taken_adm:
            errs.append(f"Admission no. {adm} is already a student here")
        elif adm in seen_adm:
            errs.append(f"Admission no. {adm} is also on row {seen_adm[adm]}")
        name = need("full_name", "Full name")
        g = sv.clean(r.get("gender", "")).upper()[:1]
        if g not in ("M", "F"):
            errs.append("Gender must be M or F")
        v: dict = {}
        for k, what, fn in (("b_form", "B-Form", lambda x: sv.id_number(x, "B-Form number")),
                            ("guardian_cnic", "Father's / guardian's CNIC", lambda x: sv.id_number(x, "father's / guardian's CNIC")),
                            ("mobile", "Mobile", lambda x: sv.mobile_number(x)),
                            ("mother_cnic", "Mother's CNIC", lambda x: sv.id_number(x, "mother's CNIC", required=False)),
                            ("mobile2", "Second contact number", lambda x: sv.mobile_number(x, "second contact number", required=False))):
            try:
                v[k] = fn(r.get(k, ""))
            except ValidationFailed as e:
                errs.append(e.message.rstrip("."))
        if v.get("b_form"):
            if v["b_form"] in taken_bform:
                errs.append(f"B-Form {v['b_form']} is already student {taken_bform[v['b_form']]}")
            elif v["b_form"] in seen_bform:
                errs.append(f"B-Form {v['b_form']} is also on row {seen_bform[v['b_form']]}")
        try:
            dob = _date(r.get("date_of_birth", ""), "Date of birth")
            if not (date(1980, 1, 1) <= dob <= today()):
                errs.append("Date of birth does not look right")
        except ValueError as e:
            errs.append(str(e)) if r.get("date_of_birth") else errs.append("Date of birth is empty")
            dob = None
        admitted = None
        if sv.clean(r.get("admitted_on", "")):
            try:
                admitted = _date(r["admitted_on"], "Date of admission")
            except ValueError as e:
                errs.append(str(e))
        father = need("father_name", "Father's name")
        # where: campus (may be empty with one campus), class, group, section letter
        cname = sv.clean(r.get("campus", "")).lower()
        campus = next((c for c in campuses if c.name.lower() == cname), None) if cname else (campuses[0] if len(campuses) == 1 else None)
        if campus is None:
            errs.append(f"Campus '{r.get('campus', '')}' is not one of the school's" if cname else "Campus is empty (the school has more than one)")
        elif scope is not None and campus.id not in scope:
            errs.append(f"{campus.name} is not a campus you look after")
        letter = sv.clean(r.get("section", "")).upper()
        cls_name = need("class", "Class")
        grp = sv.clean(r.get("group", "")).lower()
        hit = place.get((campus.id, cls_name.lower(), grp, letter)) if campus else None
        if campus and cls_name and hit is None:
            errs.append(f"There is no section {cls_name}{' ' + r.get('group', '') if grp else ''} {letter or '?'} at {campus.name} this session")
        roll = None
        if sv.clean(r.get("roll_no", "")):
            if not re.fullmatch(r"\d{1,4}", sv.clean(r["roll_no"])) or int(r["roll_no"]) < 1:
                errs.append("Roll no. must be a number")
            elif hit:
                roll = int(r["roll_no"])
                if (hit[0].id, roll) in roll_taken:
                    errs.append(f"Roll no. {roll} is already taken in {_label(hit[1], hit[2], hit[0])}")
                elif (hit[0].id, roll) in seen_roll:
                    errs.append(f"Roll no. {roll} of {_label(hit[1], hit[2], hit[0])} is also on row {seen_roll[(hit[0].id, roll)]}")
        relation = sv.clean(r.get("guardian_relation", "")) or "Father"
        relation = next((x for x in RELATIONS if x.lower() == relation.lower()), "")
        if not relation:
            errs.append("Guardian relation must be one of: " + ", ".join(RELATIONS))
        gname = sv.clean(r.get("guardian_name", ""))
        if relation and relation != "Father" and not gname:
            errs.append("Guardian's name is empty (the guardian is not the father)")
        blood = sv.clean(r.get("blood_group", "")).upper().replace(" ", "")
        if blood and blood not in BLOOD_GROUPS:
            errs.append(f"Blood group '{blood}' is not one of " + ", ".join(BLOOD_GROUPS))
        fam = {"guardian_cnic": v.get("guardian_cnic", ""), "father_name": father, "guardian_relation": relation or "Father", "guardian_name": gname,
               "mother_name": sv.clean(r.get("mother_name", "")), "mother_cnic": v.get("mother_cnic", ""), "mobile": v.get("mobile", ""),
               "mobile2": v.get("mobile2", ""), "address": sv.clean(r.get("address", ""))}
        if fam["guardian_cnic"] and fam["guardian_cnic"] in seen_family and not errs:
            first = seen_family[fam["guardian_cnic"]]
            if first["father_name"].lower() != father.lower():
                errs.append(f"The CNIC {fam['guardian_cnic']} is also on row {first['_row']} with another father's name ({first['father_name']})")
        if errs:
            problems.append({"row": r["_row"], "admission_no": adm, "name": name, "problems": errs})
            continue
        assert hit is not None and dob is not None
        seen_adm[adm] = r["_row"]
        seen_bform[v["b_form"]] = r["_row"]
        if roll:
            seen_roll[(hit[0].id, roll)] = r["_row"]
        seen_family.setdefault(fam["guardian_cnic"], {**fam, "_row": r["_row"]})
        good.append({"row": r["_row"], "admission_no": adm, "full_name": name, "gender": g, "date_of_birth": dob, "b_form": v["b_form"],
                     "religion": sv.clean(r.get("religion", "")) or "Islam", "nationality": sv.clean(r.get("nationality", "")) or "Pakistani",
                     "blood_group": blood, "medical_notes": sv.clean(r.get("medical_notes", ""))[:500],
                     "previous_school": sv.clean(r.get("previous_school", ""))[:150], "admitted_on": admitted or cur.starts_on,
                     "section": hit[0], "class": hit[1], "group": hit[2], "roll_no": roll, "family": fam,
                     "family_here": fam["guardian_cnic"] in families})
    return good, problems


@router.post("", summary="Upload the filled template. check=true only checks; otherwise every row is saved, or none if any row is wrong")
async def upload(request: Request, file: UploadFile = File(...), check: bool = Form(True), db: AsyncSession = Depends(get_db),
                 user: User = Depends(staff)) -> dict:
    rows = _rows(file.filename or "", await file.read(MAX_BYTES + 1))
    good, problems = await _check(db, user, rows)
    summary = {"rows": len(rows), "good": len(good), "problems": problems,
               "new_families": len({g["family"]["guardian_cnic"] for g in good if not g["family_here"]}),
               "classes": _by_class(good)}
    if check or problems:
        return {**summary, "saved": False}

    # every row is right: save them all (one transaction: all or nothing)
    families = {f.guardian_cnic: f for f in (await db.execute(select(Family))).scalars()}
    school = await db.get(School, 1)
    logins: list[dict] = []
    next_roll: dict[uuid.UUID, int] = {}
    for g in sorted(good, key=lambda x: x["row"]):
        f = families.get(g["family"]["guardian_cnic"])
        if f is None:
            f = Family(**g["family"])
            db.add(f)
            await db.flush()
            families[f.guardian_cnic] = f
        sec = g["section"]
        roll = g["roll_no"]
        if roll is None:
            if sec.id not in next_roll:
                next_roll[sec.id] = await sv.next_roll(db, sec.id)
            roll = next_roll[sec.id]
        next_roll[sec.id] = max(next_roll.get(sec.id, 1), roll + 1)
        st = Student(admission_no=g["admission_no"], admission_year=None, admission_serial=None, admitted_on=g["admitted_on"], uploaded=True,
                     admitted_class="",                    # not known for an uploaded student: the SLC asks for it
                     **{k: g[k] for k in ("full_name", "gender", "date_of_birth", "b_form", "religion", "nationality", "blood_group", "medical_notes",
                                          "previous_school")},
                     photo="", family_id=f.id, campus_id=sec.campus_id, section_id=sec.id, roll_no=roll, status=Status.ACTIVE)
        db.add(st)
        await db.flush()
        label = _label(g["class"], g["group"], sec)
        if f.parent_user_id is None:
            name = f.guardian_name if f.guardian_relation != "Father" and f.guardian_name else f.father_name
            pu, pw = await sv.sign_in_for(db, f.mobile, name, Role.PARENT)
            f.parent_user_id = pu.id
            logins.append({"class": label, "student": f"{st.admission_no} {st.full_name}", "who": f"Parent: {name}", "username": pu.username, "password": pw})
        if school and school.students_sign_in:
            su, pw = await sv.sign_in_for(db, st.admission_no, st.full_name, Role.STUDENT)
            st.user_id = su.id
            logins.append({"class": label, "student": f"{st.admission_no} {st.full_name}", "who": "Student", "username": su.username, "password": pw})
    await record(db, "students.upload", actor=user, entity_type="upload", entity_id=file.filename or "",
                 summary=f"Uploaded {len(good)} students from {file.filename} ({summary['new_families']} new families, {len(logins)} sign-ins made)",
                 request=request)
    logins.sort(key=lambda x: (x["class"], x["student"]))
    return {**summary, "saved": True, "logins": logins}


def _by_class(good: list[dict]) -> list[dict]:
    out: dict[str, int] = {}
    for g in good:
        k = _label(g["class"], g["group"], g["section"])
        out[k] = out.get(k, 0) + 1
    return [{"section": k, "students": n} for k, n in sorted(out.items())]
