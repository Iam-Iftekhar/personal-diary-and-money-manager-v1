"""ORM mappings for the diary and media tables.

The tables come from the Phase 1 baseline migration. ``diary_entries.tsv`` is a
generated column, so it is deliberately not mapped: PostgreSQL maintains it and
the search queries address it with SQL.
"""

from __future__ import annotations

import datetime
import uuid
from typing import Any

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ENUM, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

UUID_PK = Uuid(as_uuid=True)
TIMESTAMP = DateTime(timezone=True)

DIARY_STATUS = ENUM("draft", "published", name="diary_status", create_type=False)


class Tag(Base):
    __tablename__ = "tags"
    __table_args__ = (UniqueConstraint("id", "user_id", name="tags_id_user_unique"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(40))
    color: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())
    updated_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())


class MediaAsset(Base):
    __tablename__ = "media_assets"
    __table_args__ = (UniqueConstraint("id", "user_id", name="media_assets_id_user_unique"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    purpose: Mapped[str] = mapped_column(String(16), server_default=text("'entry_image'"))
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)
    mime: Mapped[str] = mapped_column(String(64))
    byte_size: Mapped[int] = mapped_column(Integer)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    original_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())


class DiaryEntry(Base):
    __tablename__ = "diary_entries"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="diary_entries_id_user_unique"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    title: Mapped[str] = mapped_column(String(200))
    entry_date: Mapped[datetime.date] = mapped_column(Date)
    document: Mapped[dict[str, Any]] = mapped_column(JSONB)
    content_text: Mapped[str] = mapped_column(Text, server_default=text("''"))
    status: Mapped[str] = mapped_column(DIARY_STATUS, server_default=text("'draft'"))
    is_pinned: Mapped[bool] = mapped_column(server_default=text("false"))
    is_archived: Mapped[bool] = mapped_column(server_default=text("false"))
    word_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())
    updated_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())


class DiaryEntryTag(Base):
    __tablename__ = "diary_entry_tags"

    entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK,
        ForeignKey("diary_entries.id", ondelete="CASCADE"),
        primary_key=True,
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )


class DiaryEntryMedia(Base):
    __tablename__ = "diary_entry_media"

    entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK,
        ForeignKey("diary_entries.id", ondelete="CASCADE"),
        primary_key=True,
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK,
        ForeignKey("media_assets.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )


class DiaryEntryVersion(Base):
    __tablename__ = "diary_entry_versions"
    __table_args__ = (
        UniqueConstraint("entry_id", "version", name="diary_entry_versions_entry_version_unique"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("diary_entries.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    version: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    document: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())


# SmallInteger is referenced by the version cap query only through SQL; import it
# so ruff does not flag an unused import when the module changes.
_ = SmallInteger

__all__ = [
    "DiaryEntry",
    "DiaryEntryMedia",
    "DiaryEntryTag",
    "DiaryEntryVersion",
    "MediaAsset",
    "Tag",
]
