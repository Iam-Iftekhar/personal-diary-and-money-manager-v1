"""Application settings.

There is no default for ``SECRET_KEY`` or ``DATABASE_URL``: a missing or weak
secret stops the process at startup rather than becoming an insecure default.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_SECRET_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Literal["development", "test", "production"] = "development"
    app_name: str = "Ifty"
    secret_key: SecretStr
    database_url: str = Field(description="postgresql+psycopg://user:pass@host:port/db")
    media_root: Path = Path("var/media")
    log_level: str = "INFO"

    # Where the browser reaches this application; used for reset links and for
    # the Origin check on state-changing requests.
    app_base_url: str = "http://127.0.0.1:5173"

    # Where backup.sh writes its restore point (dump name, checksums, row
    # counts, Alembic revision). The operator panel reads this file and its
    # sibling restore-drill.json; a missing file is reported as missing.
    backup_manifest_path: Path | None = Path("var/backups/restore-point.json")

    # Personal data exports: written outside MEDIA_ROOT, one hour to download,
    # one day before the archive is purged.
    export_root: Path = Path("var/exports")
    export_link_ttl_seconds: int = 3600
    export_retention_hours: int = 24

    session_cookie: str = "ifty_session"
    csrf_cookie: str = "ifty_csrf"
    session_ttl_days: int = 14
    mfa_challenge_ttl_seconds: int = 300
    mfa_attempt_limit: int = 5
    step_up_window_seconds: int = 300
    reset_token_ttl_minutes: int = 60
    login_failure_limit: int = 5
    login_failure_window_seconds: int = 900
    mfa_issuer: str = "Ifty"
    # How often the in-process recurring scheduler runs. Zero disables it.
    recurring_tick_seconds: int = 300

    @field_validator("secret_key")
    @classmethod
    def _secret_is_long_enough(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value()
        if len(raw) < MIN_SECRET_LENGTH:
            raise ValueError(
                f"SECRET_KEY must be at least {MIN_SECRET_LENGTH} characters "
                f"(got {len(raw)})"
            )
        return value

    @field_validator("database_url")
    @classmethod
    def _postgres_only(cls, value: str) -> str:
        if not value.startswith(("postgresql+psycopg://", "postgresql://")):
            raise ValueError(
                "DATABASE_URL must be a PostgreSQL URL (postgresql+psycopg://…); "
                "SQLite is not a supported target"
            )
        return value

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def cookie_secure(self) -> bool:
        return self.is_production

    @property
    def allowed_origins(self) -> tuple[str, ...]:
        return (self.app_base_url, "http://localhost:5173", "http://127.0.0.1:8000")


@lru_cache
def get_settings() -> Settings:
    return Settings()
