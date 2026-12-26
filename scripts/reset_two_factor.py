"""The owner resets a person's two-step sign-in (they lost the phone with their authenticator app). They then sign in
with their password and set it up again on their new phone; every browser they were signed in on is signed out.

    python scripts/reset_two_factor.py --username admin
On the server:  bash scripts/server/school_site.sh reset-2fa <site> <username>
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

import app.models  # noqa: E402,F401 - every table, so links between them resolve

from app.audit.service import record  # noqa: E402
from app.auth.models import User  # noqa: E402
from app.auth.usernames import normalize  # noqa: E402
from app.core.db import SessionLocal  # noqa: E402


async def main(username: str) -> int:
    username = normalize(username)
    async with SessionLocal() as s:
        u = (await s.execute(select(User).where(User.username == username))).scalar_one_or_none()
        if u is None:
            print(f"No one has the username '{username}'. Nothing changed.")
            return 1
        if u.two_factor is None:
            print(f"'{username}' has no two-step sign-in to reset. Nothing changed.")
            return 0
        await s.delete(u.two_factor)
        u.token_version += 1
        await record(s, "auth.two_factor_reset", actor_name="Owner (server)", entity_type="user", entity_id=str(u.id),
                     summary=f"Two-step sign-in reset for {u.full_name} ({u.username}) by the owner")
        await s.commit()
    print(f"Two-step sign-in reset for '{username}'. They sign in with their password and set it up again on their phone.")
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--username", required=True)
    sys.exit(asyncio.run(main(p.parse_args().username)))
