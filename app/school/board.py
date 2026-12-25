"""BISE / FBISE board results for classes 9 to 12 (December 2026).

Entered by hand for one student, or from the board's result file as a CSV with one row per student and subject:

    roll_no,board_roll_no,subject,obtained,max
    26001,412233,English,62,75
    26001,412233,Mathematics,ABS,75

roll_no is the school's roll number or the student's board registration number. "ABS" (or empty) in obtained means absent
from that paper. A file is checked as a whole first: if any line is wrong nothing is saved, and every wrong line is listed.

Rules (the owner's answers): every subject is passed at 33% of its marks; the student passes when every subject is
passed. Grades by percentage, the boards' usual scale: A+ 80, A 70, B 60, C 50, D 40, E 33, below that F (a student who
failed a subject gets no grade).
"""
from __future__ import annotations

import csv
import io
import uuid
from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ResourceNotFoundError as NotFoundError, ValidationAppError
from app.school.models import BoardResult

EXAMS = {"SSC1": ("SSC Part I", "Class 9", 12), "SSC2": ("SSC Part II", "Class 10", 13),
         "HSSC1": ("HSSC Part I", "Class 11", 14), "HSSC2": ("HSSC Part II", "Class 12", 15)}
PASS_PCT = 33.0
GRADES = ((80, "A+"), (70, "A"), (60, "B"), (50, "C"), (40, "D"), (33, "E"))
MAX_FILE = 2 * 1024 * 1024
ABSENT_WORDS = {"", "ABS", "ABSENT", "A", "-"}


def grade_of(pct: float) -> str:
    return next((g for floor, g in GRADES if pct >= floor), "F")


def subject_passed(obtained: int | None, mx: int) -> bool:
    return obtained is not None and mx > 0 and obtained * 100 >= PASS_PCT * mx


def compute(subjects: list[dict]) -> dict:
    """Totals, percentage, status and grade from the subjects."""
    if not subjects:
        raise ValidationAppError("Give at least one subject.")
    names = [s["name"].strip().lower() for s in subjects]
    if len(set(names)) != len(names):
        raise ValidationAppError("A subject is listed twice.")
    for s in subjects:
        if s["max"] <= 0:
            raise ValidationAppError(f"{s['name']}: the total marks must be more than 0.")
        if s["obtained"] is not None and not 0 <= s["obtained"] <= s["max"]:
            raise ValidationAppError(f"{s['name']}: {s['obtained']} is more than its total of {s['max']}.")
    total = sum(s["obtained"] or 0 for s in subjects)
    total_max = sum(s["max"] for s in subjects)
    pct = round(total * 100 / total_max, 2) if total_max else 0.0
    if all(s["obtained"] is None for s in subjects):
        status, grade = "ABSENT", ""
    elif all(subject_passed(s["obtained"], s["max"]) for s in subjects):
        status, grade = "PASS", grade_of(pct)
    else:
        status, grade = "FAIL", ""
    return {"total_obtained": total, "total_max": total_max, "percentage": pct, "status": status, "grade": grade}


def _exam(exam: str) -> str:
    exam = (exam or "").upper()
    if exam not in EXAMS:
        raise ValidationAppError("Choose the exam: SSC Part I or II, or HSSC Part I or II.")
    return exam


def _year(year: int) -> int:
    if not 2000 <= int(year) <= date.today().year + 1:
        raise ValidationAppError("Give the year of the exam, e.g. 2026.")
    return int(year)


def _marks(text: str) -> int | None:
    t = (text or "").strip().upper()
    if t in ABSENT_WORDS:
        return None
    if not t.isdigit():
        raise ValueError(f"'{text}' is not marks (a whole number, or ABS for absent)")
    return int(t)


class BoardResultsService:
    def __init__(self, session: AsyncSession):
        self.session = session

    # ------------------------------------------------------------------ reading
    async def _find_student(self, ref: str):
        from app.students.models import Student

        ref = (ref or "").strip()
        if not ref:
            return None
        return (await self.session.execute(select(Student).where(or_(Student.roll_number == ref, func.upper(Student.reg_number) == ref.upper()))
                                           .limit(2))).scalars().first()

    def _row(self, r: BoardResult, s=None) -> dict:
        out = {"id": str(r.id), "student_id": str(r.student_id), "exam": r.exam, "exam_label": EXAMS[r.exam][0], "class": EXAMS[r.exam][1],
               "year": r.year, "board": r.board, "board_roll_no": r.board_roll_no, "subjects": [
                   {**x, "passed": subject_passed(x.get("obtained"), int(x.get("max") or 0))} for x in r.subjects or []],
               "total_obtained": r.total_obtained, "total_max": r.total_max, "percentage": float(r.percentage), "grade": r.grade,
               "status": r.status, "remarks": r.remarks, "source": r.source}
        if s is not None:
            out.update(name=f"{s.first_name} {s.last_name}".strip(), roll_no=s.roll_number, reg_no=s.reg_number or "")
        return out

    async def list(self, *, exam: str, year: int, program_id: uuid.UUID | None = None) -> dict:
        from app.students.models import Student

        exam, year = _exam(exam), _year(year)
        q = (select(BoardResult, Student).join(Student, Student.id == BoardResult.student_id)
             .where(BoardResult.exam == exam, BoardResult.year == year))
        if program_id:
            q = q.where(Student.program_id == program_id)
        rows = (await self.session.execute(q.order_by(BoardResult.percentage.desc(), Student.roll_number))).all()
        items = [self._row(r, s) for r, s in rows]
        return {"exam": exam, "year": year, "items": items, "summary": self.summary(items)}

    @staticmethod
    def summary(items: list[dict]) -> dict:
        appeared = [i for i in items if i["status"] != "ABSENT"]
        passed = [i for i in appeared if i["status"] == "PASS"]
        grades: dict[str, int] = {}
        for i in passed:
            grades[i["grade"]] = grades.get(i["grade"], 0) + 1
        subj: dict[str, dict] = {}
        for i in appeared:
            for x in i["subjects"]:
                d = subj.setdefault(x["name"], {"name": x["name"], "appeared": 0, "passed": 0, "pct_sum": 0.0, "marked": 0, "absent": 0})
                d["appeared"] += 1                                  # absent from the paper counts as failing it
                d["passed"] += 1 if x["passed"] else 0
                if x.get("obtained") is None:
                    d["absent"] += 1
                    continue
                d["marked"] += 1
                d["pct_sum"] += x["obtained"] * 100 / x["max"]
        subjects = [{"name": d["name"], "appeared": d["appeared"], "passed": d["passed"], "absent": d["absent"],
                     "pass_pct": round(d["passed"] * 100 / d["appeared"], 1) if d["appeared"] else 0.0,
                     "average_pct": round(d["pct_sum"] / d["marked"], 1) if d["marked"] else 0.0} for d in subj.values()]
        return {"students": len(items), "appeared": len(appeared), "passed": len(passed), "failed": len(appeared) - len(passed),
                "absent": len(items) - len(appeared), "pass_pct": round(len(passed) * 100 / len(appeared), 1) if appeared else 0.0,
                "average_pct": round(sum(i["percentage"] for i in appeared) / len(appeared), 1) if appeared else 0.0,
                "grades": {g: grades.get(g, 0) for _, g in GRADES},
                "top": [{"name": i.get("name"), "roll_no": i.get("roll_no"), "percentage": i["percentage"], "grade": i["grade"]} for i in passed[:3]],
                "subjects": sorted(subjects, key=lambda x: x["pass_pct"])}

    async def for_student(self, student_id: uuid.UUID) -> list[dict]:
        rows = (await self.session.execute(select(BoardResult).where(BoardResult.student_id == student_id)
                                           .order_by(BoardResult.year, BoardResult.exam))).scalars().all()
        return [self._row(r) for r in rows]

    # ------------------------------------------------------------------ writing
    async def save(self, *, student_id: uuid.UUID, exam: str, year: int, board: str, board_roll_no: str, subjects: list[dict],
                   remarks: str, actor_id, source: str = "MANUAL") -> dict:
        from app.audit.service import AuditService
        from app.students.models import Student

        exam, year = _exam(exam), _year(year)
        s = await self.session.get(Student, student_id)
        if s is None:
            raise NotFoundError("Student not found.")
        clean = [{"name": " ".join(str(x["name"]).split())[:60], "obtained": x.get("obtained"), "max": int(x["max"])} for x in subjects]
        calc = compute(clean)
        r = (await self.session.execute(select(BoardResult).where(BoardResult.student_id == student_id, BoardResult.exam == exam,
                                                                  BoardResult.year == year))).scalar_one_or_none()
        new = r is None
        if new:
            r = BoardResult(student_id=student_id, exam=exam, year=year)
            self.session.add(r)
        r.board, r.board_roll_no, r.remarks = (board or "").strip()[:80], (board_roll_no or "").strip()[:30], (remarks or "").strip()[:200]
        r.subjects, r.source, r.entered_by = clean, source, actor_id
        for k, v in calc.items():
            setattr(r, k, v)
        await self.session.flush()
        await AuditService(self.session).log(actor_user_id=actor_id, action="school.board_result_saved", entity_type="student", entity_id=student_id,
                                             metadata={"exam": exam, "year": year, "status": r.status, "percentage": float(r.percentage), "source": source, "new": new})
        return self._row(r, s)

    async def delete(self, result_id: uuid.UUID, actor_id) -> None:
        from app.audit.service import AuditService

        r = await self.session.get(BoardResult, result_id)
        if r is None:
            raise NotFoundError("Result not found.")
        await AuditService(self.session).log(actor_user_id=actor_id, action="school.board_result_deleted", entity_type="student", entity_id=r.student_id,
                                             metadata={"exam": r.exam, "year": r.year, "percentage": float(r.percentage)})
        await self.session.delete(r)
        await self.session.flush()

    async def upload(self, *, content: bytes, exam: str, year: int, board: str, actor_id, save: bool) -> dict:
        """Check a result file; with save=True and no wrong line, save every student in it (all or nothing)."""
        exam, year = _exam(exam), _year(year)
        if len(content) > MAX_FILE:
            raise ValidationAppError("The file is larger than 2 MB. Split it into smaller files.")
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = content.decode("cp1252", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        cols = {(c or "").strip().lower(): c for c in reader.fieldnames or []}
        need = {"roll_no", "subject", "obtained", "max"}
        if not need <= set(cols):
            raise ValidationAppError("The file needs the columns roll_no, subject, obtained and max (board_roll_no is optional). "
                                     "Download the template to see the layout.")
        errors: list[dict] = []
        by: dict[str, dict] = {}
        n = 0
        for line, raw in enumerate(reader, start=2):
            row = {k: (raw.get(v) or "").strip() for k, v in cols.items()}
            if not any(row.values()):
                continue
            n += 1
            ref = row["roll_no"]
            try:
                if not row["subject"]:
                    raise ValueError("the subject is empty")
                obtained, mx = _marks(row["obtained"]), _marks(row["max"])
                if mx is None or mx <= 0:
                    raise ValueError("max must be the subject's total marks, e.g. 75")
                if obtained is not None and obtained > mx:
                    raise ValueError(f"{obtained} is more than the total of {mx}")
            except ValueError as e:
                errors.append({"line": line, "roll_no": ref, "message": str(e)})
                continue
            if ref not in by:
                st = await self._find_student(ref)
                if st is None:
                    errors.append({"line": line, "roll_no": ref, "message": "no student has this roll number or registration number"})
                    by[ref] = {"student": None, "subjects": [], "board_roll_no": ""}
                    continue
                by[ref] = {"student": st, "subjects": [], "board_roll_no": row.get("board_roll_no", "")}
            if by[ref]["student"] is None:
                continue
            if any(x["name"].lower() == row["subject"].lower() for x in by[ref]["subjects"]):
                errors.append({"line": line, "roll_no": ref, "message": f"{row['subject']} is listed twice for this student"})
                continue
            by[ref]["subjects"].append({"name": row["subject"], "obtained": obtained, "max": mx})
            if row.get("board_roll_no") and not by[ref]["board_roll_no"]:
                by[ref]["board_roll_no"] = row["board_roll_no"]
        if n == 0:
            raise ValidationAppError("The file has no results in it.")
        preview = []
        for ref, d in by.items():
            if d["student"] is None or not d["subjects"]:
                continue
            calc = compute(d["subjects"])
            preview.append({"roll_no": ref, "name": f"{d['student'].first_name} {d['student'].last_name}".strip(), "subjects": len(d["subjects"]), **calc})
        out = {"rows": n, "students": len(preview), "errors": errors, "preview": preview, "saved": 0}
        if save:
            if errors:
                raise ValidationAppError(f"{len(errors)} line(s) are wrong, so nothing was saved. Fix them and upload again.", details={"errors": errors[:200]})
            for ref, d in by.items():
                await self.save(student_id=d["student"].id, exam=exam, year=year, board=board, board_roll_no=d["board_roll_no"],
                                subjects=d["subjects"], remarks="", actor_id=actor_id, source="CSV")
            out["saved"] = len(preview)
        return out
