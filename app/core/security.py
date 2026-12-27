"""Passwords (Argon2) and the signed sign-in token kept in an HTTP-only cookie."""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import settings

_ph = PasswordHasher()
COOKIE = "school_session"
VIEW_COOKIE = "school_view"                            # a school admin viewing someone's screens, read-only (30 minutes)
VIEW_MINUTES = 30
PENDING_COOKIE = "school_two_step"                     # between the password and the authenticator code (5 minutes)


def hash_password(plain: str) -> str:
    return _ph.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, plain)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(hashed: str) -> bool:
    return _ph.check_needs_rehash(hashed)


def make_token(user_id: uuid.UUID, version: int, *, two_step: bool = False) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": str(user_id), "ver": version, "mfa": two_step, "kind": "session", "iat": now,
                       "exp": now + timedelta(hours=settings.session_hours), "jti": secrets.token_hex(8)}, settings.jwt_secret, algorithm="HS256")


def make_pending_token(user_id: uuid.UUID, version: int) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": str(user_id), "ver": version, "kind": "two_step", "iat": now, "exp": now + timedelta(minutes=5)},
                      settings.jwt_secret, algorithm="HS256")


def make_view_token(admin_id: uuid.UUID, admin_version: int, user_id: uuid.UUID) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": str(user_id), "va": str(admin_id), "va_ver": admin_version, "kind": "view", "iat": now,
                       "exp": now + timedelta(minutes=VIEW_MINUTES)}, settings.jwt_secret, algorithm="HS256")


def read_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def password_problem(pw: str, *, username: str = "") -> str | None:
    """None when the password is acceptable, else what is wrong with it."""
    if len(pw) < 8:
        return "Use at least 8 characters."
    if len(pw) > 128:
        return "Use at most 128 characters."
    if pw.lower() in {"password", "12345678", "123456789", "pakistan", "qwerty123"}:
        return "That password is too common."
    if username and username.lower() in pw.lower():
        return "Don't put your username in your password."
    if pw.isdigit() or pw.isalpha():
        return "Mix letters with numbers or symbols."
    return None
