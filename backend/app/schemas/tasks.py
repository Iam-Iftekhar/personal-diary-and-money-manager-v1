"""Request and response models for tasks.

Instants cross the wire as ISO-8601 with an offset. A naive datetime is
rejected rather than guessed at, because guessing would place the task in the
server's zone instead of the account's. ``due_at`` and ``remind_at`` are
optional and can be cleared explicitly by sending ``null``.
"""

from __future__ import annotations

import datetime
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

TaskPriority = Literal["low", "normal", "high", "urgent"]
TaskStatus = Literal["pending", "completed"]
TaskView = Literal["today", "week", "all", "overdue", "completed"]

STRICT = ConfigDict(extra="forbid")


def _clean_title(value: str) -> str:
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValueError("Give the task a title")
    return cleaned


def _aware(value: datetime.datetime | None) -> datetime.datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("task_times_need_timezone")
    if value.year < 2000 or value.year > 2100:
        raise ValueError("task_time_out_of_range")
    return value


class TaskCategoryIn(BaseModel):
    model_config = STRICT

    name: str = Field(min_length=1, max_length=60)
    color: str | None = Field(default=None, max_length=16)

    @field_validator("name")
    @classmethod
    def _clean(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Give the category a name")
        return cleaned


class TaskCategoryPatchIn(BaseModel):
    model_config = STRICT

    name: str | None = Field(default=None, min_length=1, max_length=60)
    color: str | None = Field(default=None, max_length=16)

    @field_validator("name")
    @classmethod
    def _clean(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Give the category a name")
        return cleaned


class TaskCategoryOut(BaseModel):
    id: uuid.UUID
    name: str
    color: str | None
    created_at: datetime.datetime


class TaskIn(BaseModel):
    model_config = STRICT

    title: str = Field(min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=4000)
    priority: TaskPriority = "normal"
    due_at: datetime.datetime | None = None
    remind_at: datetime.datetime | None = None
    category_id: uuid.UUID | None = None

    @field_validator("title")
    @classmethod
    def _clean(cls, value: str) -> str:
        return _clean_title(value)

    @field_validator("due_at", "remind_at")
    @classmethod
    def _check_instant(
        cls, value: datetime.datetime | None
    ) -> datetime.datetime | None:
        return _aware(value)


class TaskPatchIn(BaseModel):
    model_config = STRICT

    title: str | None = Field(default=None, min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=4000)
    priority: TaskPriority | None = None
    status: TaskStatus | None = None
    due_at: datetime.datetime | None = None
    remind_at: datetime.datetime | None = None
    category_id: uuid.UUID | None = None

    @field_validator("title")
    @classmethod
    def _clean(cls, value: str | None) -> str | None:
        return None if value is None else _clean_title(value)

    @field_validator("due_at", "remind_at")
    @classmethod
    def _check_instant(
        cls, value: datetime.datetime | None
    ) -> datetime.datetime | None:
        return _aware(value)


class TaskOut(BaseModel):
    id: uuid.UUID
    title: str
    notes: str | None
    priority: str
    status: str
    due_at: datetime.datetime | None
    remind_at: datetime.datetime | None
    completed_at: datetime.datetime | None
    category_id: uuid.UUID | None
    category_name: str | None
    overdue: bool
    created_at: datetime.datetime
    updated_at: datetime.datetime


class TaskSummaryOut(BaseModel):
    overdue: int
    today: int
    week: int
    pending: int
    completed_today: int
