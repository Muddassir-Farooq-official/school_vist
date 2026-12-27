"""How complete a student's record is: the Students list's Profile % and the record sheet's card (as in vist_lms)."""
from __future__ import annotations

from typing import Any

# admission already needs these, so every student has them
_ALWAYS = ("Full name", "Gender", "Date of birth", "B-Form", "Father's name", "Guardian's CNIC", "Mobile number")


def student_profile(s: Any, f: Any) -> dict:
    optional = [("Photo", s.photo), ("Blood group", s.blood_group), ("Mother's name", f.mother_name),
                ("Mother's CNIC", f.mother_cnic), ("Home address", f.address), ("Second contact number", f.mobile2)]
    missing = [name for name, value in optional if not (value or "").strip()]
    total = len(_ALWAYS) + len(optional)
    done = total - len(missing)
    return {"percent": round(100 * done / total), "done": done, "total": total, "missing": missing}


def staff_profile(p: Any) -> dict:
    """An employee's record: the details the office needs for pay, attendance and a contract."""
    if p is None:
        fields = [("Designation", ""), ("CNIC", ""), ("Mobile", ""), ("Gender", ""), ("Joined on", ""), ("Qualification", ""), ("Address", "")]
    else:
        fields = [("Designation", p.designation), ("CNIC", p.cnic), ("Mobile", p.mobile), ("Gender", p.gender),
                  ("Joined on", "x" if p.joined_on else ""), ("Qualification", p.qualification), ("Address", p.address)]
    missing = [name for name, value in fields if not (value or "").strip()]
    total = len(fields) + 1                    # the name is always there
    done = total - len(missing)
    return {"percent": round(100 * done / total), "done": done, "total": total, "missing": missing}
