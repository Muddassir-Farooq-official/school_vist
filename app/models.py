"""Every table, imported in one place (migrations and the app's start-up use it)."""
from app.audit.models import AuditEvent  # noqa: F401
from app.auth.models import TwoFactor, User, UserRole  # noqa: F401
