"""The rules behind admitting a student: identity numbers, the admission number, the family, sign-ins, the photo."""
from __future__ import annotations

import io
import re
import secrets
import uuid
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import Role, User, UserRole
from app.auth.usernames import normalize
from app.core.config import settings
from app.core.errors import ValidationFailed
from app.core.security import hash_password
from app.students.models import Status, Student

# Who works with student records (owner's decision): admins, the principal and accounts on every campus; a campus head
# on their own campus only.
STAFF = (Role.ADMIN, Role.PRINCIPAL, Role.CAMPUS_HEAD, Role.ACCOUNTS)
ALL_CAMPUSES = (Role.ADMIN, Role.PRINCIPAL, Role.ACCOUNTS)


def campus_scope(user: User) -> set[uuid.UUID] | None:
    """None = every campus; otherwise the campuses this person's campus-head role covers (maybe none)."""
    if any(r in user.role_codes for r in ALL_CAMPUSES):
        return None
    return {r.campus_id for r in user.roles if r.role == Role.CAMPUS_HEAD and r.campus_id is not None}


def in_scope(user: User, campus_id: uuid.UUID) -> bool:
    scope = campus_scope(user)
    return scope is None or campus_id in scope


# ------------------------------------------------------------------ CNIC and B-Form: 13 digits, written 12345-1234567-1
def id_number(raw: str, what: str, *, required: bool = True) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if not digits and not required:
        return ""
    if len(digits) != 13:
        raise ValidationFailed(f"The {what} must have 13 digits, like 12345-1234567-1.")
    return f"{digits[:5]}-{digits[5:12]}-{digits[12]}"


def mobile_number(raw: str, what: str = "mobile number", *, required: bool = True) -> str:
    if not (raw or "").strip() and not required:
        return ""
    n = normalize(raw or "")
    if not re.fullmatch(r"03\d{9}", n):
        raise ValidationFailed(f"The {what} must be a Pakistani mobile number, like 0300-1234567.")
    return n


def clean(v: str) -> str:
    return re.sub(r"\s+", " ", v or "").strip()


# ------------------------------------------------------------------ admission numbers: 2026-001, one serial for the school
async def next_admission_no(db: AsyncSession, year: int) -> tuple[str, int]:
    """The next number of the year; one an uploaded student already has (their old number) is passed over."""
    while True:
        n: int = (await db.execute(text("INSERT INTO admission_counters (year, last) VALUES (:y, 1) ON CONFLICT (year) DO UPDATE "
                                        "SET last = admission_counters.last + 1 RETURNING last"), {"y": year})).scalar_one()
        no = f"{year}-{n:03d}"
        if not (await db.execute(select(Student.id).where(Student.admission_no == no))).first():
            return no, n


async def next_roll(db: AsyncSession, section_id: uuid.UUID) -> int:
    top = (await db.execute(select(func.max(Student.roll_no)).where(Student.section_id == section_id, Student.status == Status.ACTIVE))).scalar_one()
    return (top or 0) + 1


# ------------------------------------------------------------------ sign-ins
_WORDS = "abcdefghjkmnpqrstuvwxyz"


def first_password() -> str:
    """Easy to read out or print: four letters, a dash, four digits (no 0/o or 1/l to confuse)."""
    return "".join(secrets.choice(_WORDS) for _ in range(4)) + "-" + "".join(secrets.choice("23456789") for _ in range(4))


async def sign_in_for(db: AsyncSession, username: str, full_name: str, role: str) -> tuple[User, str | None]:
    """The person with this username, given the role. A new person gets a first password (returned once, never stored
    in the clear); an existing one keeps theirs (None)."""
    user = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
    if user is not None:
        if role not in user.role_codes:
            user.roles.append(UserRole(role=role))
        return user, None
    pw = first_password()
    user = User(username=username, full_name=full_name, password_hash=hash_password(pw), must_change_password=True, is_active=True, token_version=1)
    user.roles = [UserRole(role=role)]
    db.add(user)
    await db.flush()
    return user, pw


async def new_password(db: AsyncSession, user: User) -> str:
    pw = first_password()
    user.password_hash, user.must_change_password, user.is_active = hash_password(pw), True, True
    user.token_version += 1
    return pw


# ------------------------------------------------------------------ photos
MAX_PHOTO = 6 * 1024 * 1024


def photo_dir() -> Path:
    d = Path(settings.storage_local_path) / "photos"
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_photo(data: bytes) -> str:
    """Checks the picture, turns it upright, makes it at most 600 px and a plain JPEG (no hidden data), and keeps it
    under a new random name. Returns that name."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    if len(data) > MAX_PHOTO:
        raise ValidationFailed("The photo is too large (at most 6 MB).")
    try:
        raw = Image.open(io.BytesIO(data))
        if raw.format not in ("JPEG", "PNG", "WEBP"):
            raise ValidationFailed("The photo must be a JPEG, PNG or WebP picture.")
        img = ImageOps.exif_transpose(raw).convert("RGB")
    except (UnidentifiedImageError, OSError):
        raise ValidationFailed("That file is not a picture.") from None
    if min(img.size) < 120:
        raise ValidationFailed("The photo is too small: use one at least 120 pixels wide.")
    img.thumbnail((600, 600))
    name = f"{uuid.uuid4().hex}.jpg"
    img.save(photo_dir() / name, "JPEG", quality=85)
    return name


def photo_path(name: str) -> Path | None:
    if not re.fullmatch(r"[0-9a-f]{32}\.jpg", name or ""):
        return None
    p = photo_dir() / name
    return p if p.is_file() else None
