"""Request and response models for the diary and media endpoints."""

from __future__ import annotations

import datetime
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

TITLE_MAX = 200


class TagIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    color: str | None = Field(default=None, max_length=16)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Choose a tag name")
        return cleaned


class TagPatchIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    color: str | None = Field(default=None, max_length=16)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Choose a tag name")
        return cleaned


class TagOut(BaseModel):
    id: uuid.UUID
    name: str
    color: str | None


class TagWithCountOut(TagOut):
    entry_count: int


class EntryCreateIn(BaseModel):
    title: str = Field(min_length=1, max_length=TITLE_MAX)
    entry_date: datetime.date | None = None
    document: dict[str, Any] | None = None
    status: Literal["draft", "published"] = "draft"
    is_pinned: bool = False
    is_archived: bool = False
    tag_ids: list[uuid.UUID] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Give the entry a title")
        if len(cleaned) > TITLE_MAX:
            raise ValueError(f"Use at most {TITLE_MAX} characters")
        return cleaned


class EntryPatchIn(BaseModel):
    title: str | None = Field(default=None, max_length=TITLE_MAX)
    entry_date: datetime.date | None = None
    document: dict[str, Any] | None = None
    status: Literal["draft", "published"] | None = None
    is_pinned: bool | None = None
    is_archived: bool | None = None
    tag_ids: list[uuid.UUID] | None = None
    version: int | None = Field(default=None, ge=1)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Give the entry a title")
        if len(cleaned) > TITLE_MAX:
            raise ValueError(f"Use at most {TITLE_MAX} characters")
        return cleaned


class EntrySummaryOut(BaseModel):
    id: uuid.UUID
    title: str
    entry_date: datetime.date
    status: str
    is_pinned: bool
    is_archived: bool
    word_count: int
    version: int
    created_at: datetime.datetime
    updated_at: datetime.datetime
    excerpt: str
    tags: list[TagOut]


class EntryOut(EntrySummaryOut):
    document: dict[str, Any]


class EntryListOut(BaseModel):
    items: list[EntrySummaryOut]
    next_cursor: str | None


class CalendarDayOut(BaseModel):
    date: datetime.date
    count: int


class CalendarOut(BaseModel):
    month: str
    days: list[CalendarDayOut]


class VersionSummaryOut(BaseModel):
    version: int
    title: str
    created_at: datetime.datetime


class VersionListOut(BaseModel):
    versions: list[VersionSummaryOut]


class VersionOut(BaseModel):
    version: int
    title: str
    document: dict[str, Any]
    created_at: datetime.datetime


class MediaAssetOut(BaseModel):
    id: uuid.UUID
    mime: str
    width: int
    height: int
    byte_size: int
    original_name: str | None


class MediaUploadOut(BaseModel):
    assets: list[MediaAssetOut]
