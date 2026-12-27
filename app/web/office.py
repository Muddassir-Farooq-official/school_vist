"""Other offices (11.7), as in vist_lms: a school admin opens the Principal's or the Accounts office with their own
sign-in, to work as that office does: its menu and its home page. Their rights stay a school admin's (they can do all
of it anyway); only what is shown changes. A cookie keeps the office while they move between pages."""
from __future__ import annotations

from fastapi import Request

from app.auth.models import Role, User

OFFICE_COOKIE = "school_office"
OFFICES = {Role.PRINCIPAL: "Principal's office", Role.ACCOUNTS: "Accounts office"}


def office_of(request: Request, user: User | None) -> str | None:
    """The office a school admin has open, if any (never while viewing someone)."""
    if user is None or Role.ADMIN not in user.base_role_codes or getattr(user, "viewing_by", None) is not None:
        return None
    o = request.cookies.get(OFFICE_COOKIE, "")
    return o if o in OFFICES else None
