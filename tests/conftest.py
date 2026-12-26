"""Tests run against a real PostgreSQL and Redis (DATABASE_URL, REDIS_URL; APP_ENV=test). The tables are made once per
run; every test starts with them empty."""
from __future__ import annotations

import os

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("COOKIE_SECURE", "false")

import httpx  # noqa: E402
import pytest  # noqa: E402

pytest_plugins = ["tests.school_fixtures"]
from sqlalchemy import create_engine, text  # noqa: E402

import app.models  # noqa: E402,F401
from app.core.config import settings  # noqa: E402
from app.core.db import Base, SessionLocal  # noqa: E402

assert settings.app_env == "test", "Tests need APP_ENV=test (they empty the database)."


@pytest.fixture(scope="session", autouse=True)
def _schema():
    eng = create_engine(settings.sync_url)
    Base.metadata.drop_all(eng)
    with eng.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS alembic_version"))
    Base.metadata.create_all(eng)
    yield
    eng.dispose()


@pytest.fixture(autouse=True)
async def _clean():
    yield
    async with SessionLocal() as s:
        names = ", ".join(t.name for t in reversed(Base.metadata.sorted_tables))
        await s.execute(text(f"TRUNCATE {names} CASCADE"))
        await s.commit()
    from app.core import ratelimit

    try:
        async for k in ratelimit.client().scan_iter("login:*"):
            await ratelimit.client().delete(k)
    except Exception:  # noqa: BLE001
        pass
    ratelimit._client = None


@pytest.fixture
async def client():
    from app.main import app

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
async def make_user():
    from app.auth.models import User, UserRole
    from app.core.security import hash_password

    async def make(username="EMP-0001", password="Start#2026x", roles=("ADMIN",), must_change=False, name="Test Person", active=True):
        async with SessionLocal() as s:
            u = User(username=username, full_name=name, password_hash=hash_password(password), must_change_password=must_change,
                     is_active=active, token_version=1)
            u.roles = [UserRole(role=r) for r in roles]
            s.add(u)
            await s.commit()
            return u

    return make


async def sign_in(client, username="EMP-0001", password="Start#2026x"):
    r = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()
