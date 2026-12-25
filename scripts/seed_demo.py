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

from app.auth.models import Role, User, UserRole  # noqa: E402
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
        await s.commit()
    print(f"Sample data ready: {made} people.")
    print(f"Sample logins (password {PW} for all; the administrator keeps their own password):")
    for username, name, roles in PEOPLE:
        print(f"    {username:<14} {name} ({', '.join(Role.LABELS[r] for r in roles)})")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
