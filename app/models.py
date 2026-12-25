"""Every table, imported in one place (migrations and the app's start-up use it)."""
from app.auth.models import User, UserRole  # noqa: F401
