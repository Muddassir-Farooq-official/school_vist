"""Settings, read from the environment (and .env). Unknown variables are ignored, so a site's .env from an older version
still starts the app."""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    app_env: str = "development"                  # development | test | production
    debug: bool = False
    app_name: str = "School"
    institute_name: str = "School"
    institute_timezone: str = "Asia/Karachi"
    public_url: str = ""
    demo_site: bool = False

    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/school"
    database_url_sync: str = ""
    migration_database_url: str = ""
    db_pool_size: int = 10
    db_max_overflow: int = 20
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret: str = Field(default="dev-only-secret-change-me-dev-only-secret-change-me", min_length=32)
    session_hours: int = 12                        # a sign-in lasts this long without activity limits
    cookie_secure: bool = True
    login_per_minute: int = Field(default=10, alias="rate_limit_login_per_minute")
    login_per_username_per_hour: int = Field(default=20, alias="rate_limit_login_per_username_per_hour")
    two_factor_for_admins: bool = True                 # school admins must use an authenticator app
    console_token: str = ""                            # the owner console's key for this school (school_site.sh console-link)

    storage_local_path: str = "var/storage"

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def sync_url(self) -> str:
        url = self.migration_database_url or self.database_url_sync or self.database_url
        return url.replace("+asyncpg", "+psycopg")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
