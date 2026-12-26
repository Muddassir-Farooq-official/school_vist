"""Create the school's first administrator (deploy: a new site), or reset that person's password.

    python scripts/create_admin.py --username admin --password-env SV_ADMIN_PASSWORD [--name "School admin"] [--reset]

The password is read from the environment variable named, never from the command line. A new administrator must
choose their own password at first sign-in.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

import app.models  # noqa: E402,F401 - every table, so links between them resolve

from app.audit.service import record  # noqa: E402
from app.auth.models import Role, User, UserRole  # noqa: E402
from app.auth.usernames import normalize  # noqa: E402
from app.core.db import SessionLocal  # noqa: E402
from app.core.security import hash_password  # noqa: E402


async def main(username: str, password: str, name: str, reset: bool) -> int:
    username = normalize(username)
    async with SessionLocal() as s:
        u = (await s.execute(select(User).where(User.username == username))).scalar_one_or_none()
        if u is not None and not reset:
            print(f"'{username}' already exists; nothing changed (use --reset to give a new password).")
            return 0
        if u is None:
            u = User(username=username, full_name=name, password_hash=hash_password(password), must_change_password=True,
                     is_active=True, token_version=1)
            u.roles.append(UserRole(role=Role.ADMIN))
            s.add(u)
            await s.flush()
            await record(s, "auth.admin_created", actor_name="Owner (server)", entity_type="user", entity_id=str(u.id),
                         summary=f"Administrator {username} created")
            print(f"Administrator '{username}' created; they choose their own password at first sign-in.")
        else:
            u.password_hash, u.must_change_password, u.is_active = hash_password(password), True, True
            u.token_version += 1
            if Role.ADMIN not in u.role_codes:
                u.roles.append(UserRole(role=Role.ADMIN))
            await record(s, "auth.password_reset", actor_name="Owner (server)", entity_type="user", entity_id=str(u.id),
                         summary=f"Password reset for {username} by the owner")
            print(f"'{username}' has a new password and must change it at the next sign-in.")
        await s.commit()
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--username", default="admin")
    p.add_argument("--password-env", required=True)
    p.add_argument("--name", default="School admin")
    p.add_argument("--reset", action="store_true")
    a = p.parse_args()
    pw = os.environ.get(a.password_env, "")
    if len(pw) < 12:
        raise SystemExit(f"{a.password_env} must hold a password of at least 12 characters.")
    sys.exit(asyncio.run(main(a.username, pw, a.name, a.reset)))
