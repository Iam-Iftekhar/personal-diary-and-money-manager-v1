"""ORM mappings for the identity tables created in Phase 1.

The tables themselves come from the baseline migration; these classes describe
them so the API can work with objects instead of raw SQL. No DDL is generated
from them.
"""

from __future__ import annotations

import datetime
import uuid
from typing import Any

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    SmallInteger,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ENUM, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

UUID_PK = Uuid(as_uuid=True)
TIMESTAMP = DateTime(timezone=True)

# The types themselves are created by the baseline migration; these declarations
# only teach SQLAlchemy to cast values on the way in.
USER_ROLE = ENUM("user", "admin", name="user_role", create_type=False)
USER_STATUS = ENUM("active", "suspended", name="user_status", create_type=False)
MFA_STATE = ENUM("disabled", "pending", "enabled", name="mfa_state", create_type=False)


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    display_name: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(USER_ROLE, server_default=text("'user'"))
    status: Mapped[str] = mapped_column(USER_STATUS, server_default=text("'active'"))
    mfa_state: Mapped[str] = mapped_column(MFA_STATE, server_default=text("'disabled'"))
    mfa_secret_enc: Mapped[bytes | None] = mapped_column(nullable=True)
    mfa_confirmed_at: Mapped[datetime.datetime | None] = mapped_column(TIMESTAMP, nullable=True)
    last_totp_step: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), server_default=text("'Asia/Dhaka'"))
    currency: Mapped[str] = mapped_column(String(3), server_default=text("'BDT'"))
    week_starts_on: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    last_login_at: Mapped[datetime.datetime | None] = mapped_column(TIMESTAMP, nullable=True)
    password_changed_at: Mapped[datetime.datetime] = mapped_column(
        TIMESTAMP, server_default=func.now()
    )
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())
    updated_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())

    session_rows: Mapped[list[UserSession]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def has_second_factor(self) -> bool:
        return self.mfa_confirmed_at is not None


class UserSession(Base):
    __tablename__ = "sessions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    second_factor_at: Mapped[datetime.datetime | None] = mapped_column(TIMESTAMP, nullable=True)
    reauthenticated_at: Mapped[datetime.datetime | None] = mapped_column(
        TIMESTAMP, nullable=True
    )
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())
    last_used_at: Mapped[datetime.datetime | None] = mapped_column(TIMESTAMP, nullable=True)
    expires_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP)
    revoked_at: Mapped[datetime.datetime | None] = mapped_column(TIMESTAMP, nullable=True)

    user: Mapped[User] = relationship(back_populates="session_rows")


class MfaChallenge(Base):
    __tablename__ = "mfa_challenges"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP)
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    consumed_at: Mapped[datetime.datetime | None] = mapped_column(TIMESTAMP, nullable=True)
    ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP)
    used_at: Mapped[datetime.datetime | None] = mapped_column(TIMESTAMP, nullable=True)
    requested_ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())


class MfaRecoveryCode(Base):
    __tablename__ = "mfa_recovery_codes"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    code_hash: Mapped[str] = mapped_column(String(64))
    used_at: Mapped[datetime.datetime | None] = mapped_column(TIMESTAMP, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_role: Mapped[str | None] = mapped_column(String(16), nullable=True)
    action: Mapped[str] = mapped_column(String(64))
    target_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    target_id: Mapped[uuid.UUID | None] = mapped_column(UUID_PK, nullable=True)
    ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    event_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())


__all__ = [
    "AuditEvent",
    "MfaChallenge",
    "MfaRecoveryCode",
    "PasswordResetToken",
    "User",
    "UserSession",
]
