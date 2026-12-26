"""Each role's menu: only what that person does (at most about 8 items). Phases add their pages here."""
from __future__ import annotations

from app.auth.models import Role

# (key, label, path, roles that see it)
ITEMS: list[tuple[str, str, str, tuple[str, ...]]] = [
    ("home", "Home", "/home", Role.ALL),
    ("students", "Students", "/students", (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.ACCOUNTS)),
    ("admissions", "Admissions", "/admissions", (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.ACCOUNTS)),
    ("marking", "Test marks", "/admissions/marking", (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.TEACHER)),
    ("setup", "School setup", "/admin/setup", (Role.ADMIN,)),
    ("audit", "Audit log", "/admin/audit", (Role.ADMIN,)),
    ("password", "Change password", "/account/password", Role.ALL),
    ("two-step", "Two-step sign-in", "/account/two-step", (Role.ADMIN,)),
]


def menu_for(roles: list[str]) -> list[dict]:
    mine = set(roles)
    return [{"key": k, "label": label, "path": path} for k, label, path, who in ITEMS if mine & set(who)]
