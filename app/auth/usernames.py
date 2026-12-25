"""One shape for every username: staff sign in with their employee code, parents with their mobile number, students with
their admission number. A mobile is stored as 03001234567 whichever way it is typed (+92 300 1234567, 0300-1234567);
anything else is kept as typed, without spaces, in capitals (emp-0001 -> EMP-0001, 2026-001 stays 2026-001)."""
from __future__ import annotations

import re

_MOBILE = re.compile(r"^(?:\+?92|0092|0)?3\d{9}$")


def normalize(raw: str) -> str:
    v = re.sub(r"\s+", "", (raw or "").strip())
    digits = re.sub(r"[\-()]", "", v)
    if _MOBILE.match(digits):
        return "0" + digits[-10:]
    return v.upper()


def is_mobile(username: str) -> bool:
    return bool(re.fullmatch(r"03\d{9}", username))
