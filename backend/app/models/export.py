"""The export job row.

The table already exists in the baseline migration; this class only teaches
SQLAlchemy how to read and write it. An export is a *portable copy of one
person's data*, not a database backup: the archive is built from owner-scoped
queries, written outside `MEDIA_ROOT`, served once, then purged.
"""

from __future__ import annotations

import datetime
import uuid

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, Uuid, func, text
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

UUID_PK = Uuid(as_uuid=True)
TIMESTAMP = DateTime(timezone=True)
EXPORT_STATUS = ENUM(
    "queued", "running", "ready", "failed", "expired", name="export_status", create_type=False
)


class ExportJob(Base):
    __tablename__ = "export_jobs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    status: Mapped[str] = mapped_column(EXPORT_STATUS, server_default=text("'queued'"))
    storage_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    byte_size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expires_at: Mapped[datetime.datetime | None] = mapped_column(TIMESTAMP, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())
    completed_at: Mapped[datetime.datetime | None] = mapped_column(TIMESTAMP, nullable=True)


__all__ = ["ExportJob"]
