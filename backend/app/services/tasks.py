"""Task time: local days, week windows, and overdue arithmetic.

A task's due instant is absolute (``timestamptz``), but "today" and "this week"
are decided by the account's timezone, not by the server's. That is the whole
reason this module exists: a task due at 23:30 in Dhaka belongs to a different
calendar day than the same instant in UTC, and an evening in one zone is
already tomorrow in another.

Windows are half-open — ``[start, end)`` — so midnight belongs to exactly one
day and a task cannot appear twice. Boundaries are converted back to UTC-aware
instants for the query, and ``zoneinfo`` supplies the offset (including DST)
for the local midnight, so no offset is ever hard-coded.
"""

from __future__ import annotations

import datetime
import uuid
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Task, TaskCategory, User
from app.schemas.tasks import TaskOut, TaskPriority, TaskSummaryOut, TaskView

FALLBACK_ZONE = "UTC"
DEFAULT_LIMIT = 200


def zone_for(name: str | None) -> ZoneInfo:
    """The account's zone, falling back to UTC rather than failing a read."""
    try:
        return ZoneInfo(name or FALLBACK_ZONE)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(FALLBACK_ZONE)


def local_date(instant: datetime.datetime, zone: ZoneInfo) -> datetime.date:
    return instant.astimezone(zone).date()


def _midnight(day: datetime.date, zone: ZoneInfo) -> datetime.datetime:
    """Local midnight as a UTC-aware instant.

    ``combine`` keeps the zone attached, so the result carries the correct
    offset for that date even across a DST change.
    """
    return datetime.datetime.combine(day, datetime.time.min, tzinfo=zone)


def day_window(
    day: datetime.date, zone: ZoneInfo
) -> tuple[datetime.datetime, datetime.datetime]:
    return _midnight(day, zone), _midnight(day + datetime.timedelta(days=1), zone)


def week_window(
    day: datetime.date, zone: ZoneInfo, week_starts_on: int
) -> tuple[datetime.datetime, datetime.datetime]:
    """The seven days containing ``day``, starting on the account's first day.

    ``week_starts_on`` follows the account column: 0 is Sunday through 6 is
    Saturday. ``date.weekday()`` starts at Monday, so the day has to be moved
    onto the same scale before the offset is taken.
    """
    weekday = (day.weekday() + 1) % 7
    offset = (weekday - week_starts_on) % 7
    start = day - datetime.timedelta(days=offset)
    return _midnight(start, zone), _midnight(start + datetime.timedelta(days=7), zone)


def is_overdue(
    *, status: str, due_at: datetime.datetime | None, now: datetime.datetime
) -> bool:
    return status == "pending" and due_at is not None and due_at < now


# ---------------------------------------------------------------- views and rows


def view_conditions(user: User, view: TaskView, now: datetime.datetime) -> list[Any]:
    """Conditions for a view, always including tenancy.

    Every view starts with the owner filter so a count can never be run
    unscoped. The list routes, the summary and the dashboard's today strip are
    all built from this one function, so they cannot disagree about what
    "today" means.
    """
    zone = zone_for(user.timezone)
    today = local_date(now, zone)
    owner = Task.user_id == user.id
    if view == "completed":
        return [owner, Task.status == "completed"]
    if view == "overdue":
        return [
            owner,
            Task.status == "pending",
            Task.due_at.is_not(None),
            Task.due_at < now,
        ]
    if view == "today":
        start, end = day_window(today, zone)
        return [
            owner,
            Task.status == "pending",
            Task.due_at.is_not(None),
            Task.due_at >= start,
            Task.due_at < end,
        ]
    if view == "week":
        start, end = week_window(today, zone, user.week_starts_on)
        return [
            owner,
            Task.status == "pending",
            Task.due_at.is_not(None),
            Task.due_at >= start,
            Task.due_at < end,
        ]
    return [owner, Task.status == "pending"]


def task_out(task: Task, category_name: str | None, now: datetime.datetime) -> TaskOut:
    return TaskOut(
        id=task.id,
        title=task.title,
        notes=task.notes,
        priority=task.priority,
        status=task.status,
        due_at=task.due_at,
        remind_at=task.remind_at,
        completed_at=task.completed_at,
        category_id=task.category_id,
        category_name=category_name,
        overdue=is_overdue(status=task.status, due_at=task.due_at, now=now),
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


async def _count(db: AsyncSession, conditions: list[Any]) -> int:
    return int(
        await db.scalar(select(func.count()).select_from(Task).where(*conditions)) or 0
    )


async def load_tasks(
    db: AsyncSession,
    user: User,
    *,
    view: TaskView,
    now: datetime.datetime,
    priority: TaskPriority | None = None,
    category_id: uuid.UUID | None = None,
    q: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> list[TaskOut]:
    """One page of a view, with the category name joined in one query."""
    conditions = view_conditions(user, view, now)
    if priority is not None:
        conditions.append(Task.priority == priority)
    if category_id is not None:
        conditions.append(Task.category_id == category_id)
    if q:
        pattern = f"%{q}%"
        conditions.append(Task.title.ilike(pattern) | Task.notes.ilike(pattern))
    ordering: list[Any] = (
        [Task.completed_at.desc(), Task.created_at.desc()]
        if view == "completed"
        else [
            Task.due_at.asc().nulls_last(),
            Task.priority.desc(),
            Task.created_at.desc(),
        ]
    )
    rows = (
        await db.execute(
            select(Task, TaskCategory.name)
            .outerjoin(
                TaskCategory,
                (TaskCategory.id == Task.category_id)
                & (TaskCategory.user_id == Task.user_id),
            )
            .where(*conditions)
            .order_by(*ordering)
            .limit(limit)
        )
    ).all()
    return [task_out(task, name, now) for task, name in rows]


async def summarise(
    db: AsyncSession, user: User, now: datetime.datetime
) -> TaskSummaryOut:
    """The counts the list views would return, from the very same conditions."""
    zone = zone_for(user.timezone)
    start, end = day_window(local_date(now, zone), zone)
    return TaskSummaryOut(
        overdue=await _count(db, view_conditions(user, "overdue", now)),
        today=await _count(db, view_conditions(user, "today", now)),
        week=await _count(db, view_conditions(user, "week", now)),
        pending=await _count(db, view_conditions(user, "all", now)),
        completed_today=await _count(
            db,
            [
                Task.user_id == user.id,
                Task.status == "completed",
                Task.completed_at.is_not(None),
                Task.completed_at >= start,
                Task.completed_at < end,
            ],
        ),
    )


__all__ = [
    "DEFAULT_LIMIT",
    "day_window",
    "is_overdue",
    "load_tasks",
    "local_date",
    "summarise",
    "task_out",
    "view_conditions",
    "week_window",
    "zone_for",
]
