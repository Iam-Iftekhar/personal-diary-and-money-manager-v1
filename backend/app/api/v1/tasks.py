"""Tasks: the checklist, its categories, views, reminders and summary.

The rules the routes enforce on top of the database:

* every id is looked up with the caller's ``user_id`` in the same query, so a
  foreign id is a 404 and never a 403;
* "today" and "this week" are computed in the account's timezone, and
  "overdue" is computed from the clock — no stored flag can go stale;
* completing a task stamps ``completed_at`` in the same write that changes
  ``status``, so the two can never disagree;
* a reminder is a ``remind_at`` in the past on a pending task; dismissing it
  clears the instant rather than hiding a row the server would return again.
"""

from __future__ import annotations

import datetime
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ReadyAuth, SessionDep, verify_csrf
from app.models import Task, TaskCategory
from app.schemas.tasks import (
    TaskCategoryIn,
    TaskCategoryOut,
    TaskCategoryPatchIn,
    TaskIn,
    TaskOut,
    TaskPatchIn,
    TaskPriority,
    TaskSummaryOut,
    TaskView,
)
from app.services import audit
from app.services.tasks import DEFAULT_LIMIT, load_tasks, summarise, task_out

router = APIRouter(prefix="/api/v1/tasks", tags=["tasks"])

MAX_LIMIT = 500
REMINDER_LIMIT = 20


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


async def _load_category(
    db: AsyncSession, user_id: uuid.UUID, category_id: uuid.UUID
) -> TaskCategory:
    category = await db.scalar(
        select(TaskCategory).where(
            TaskCategory.id == category_id, TaskCategory.user_id == user_id
        )
    )
    if category is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="task_category_not_found"
        )
    return category


def _category_out(category: TaskCategory) -> TaskCategoryOut:
    return TaskCategoryOut(
        id=category.id,
        name=category.name,
        color=category.color,
        created_at=category.created_at,
    )


# -------------------------------------------------------------------- categories


@router.get("/categories", response_model=list[TaskCategoryOut])
async def list_categories(auth: ReadyAuth, db: SessionDep) -> list[TaskCategoryOut]:
    rows = await db.scalars(
        select(TaskCategory)
        .where(TaskCategory.user_id == auth.user.id)
        .order_by(TaskCategory.name)
    )
    return [_category_out(row) for row in rows]


@router.post(
    "/categories",
    status_code=status.HTTP_201_CREATED,
    response_model=TaskCategoryOut,
    dependencies=[Depends(verify_csrf)],
)
async def create_category(
    payload: TaskCategoryIn, request: Request, auth: ReadyAuth, db: SessionDep
) -> TaskCategoryOut:
    category = TaskCategory(
        user_id=auth.user.id, name=payload.name, color=payload.color
    )
    db.add(category)
    try:
        await db.flush()
    except IntegrityError as error:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="task_category_exists"
        ) from error
    await audit.record(
        db,
        "tasks.category.created",
        actor=auth.user,
        target_type="task_category",
        target_id=category.id,
        request=request,
    )
    await db.commit()
    return _category_out(category)


@router.patch(
    "/categories/{category_id}",
    response_model=TaskCategoryOut,
    dependencies=[Depends(verify_csrf)],
)
async def update_category(
    category_id: uuid.UUID,
    payload: TaskCategoryPatchIn,
    request: Request,
    auth: ReadyAuth,
    db: SessionDep,
) -> TaskCategoryOut:
    category = await _load_category(db, auth.user.id, category_id)
    fields = payload.model_fields_set
    if "name" in fields and payload.name is not None:
        category.name = payload.name
    if "color" in fields:
        category.color = payload.color
    try:
        await db.flush()
    except IntegrityError as error:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="task_category_exists"
        ) from error
    await audit.record(
        db,
        "tasks.category.updated",
        actor=auth.user,
        target_type="task_category",
        target_id=category.id,
        request=request,
    )
    await db.commit()
    return _category_out(category)


@router.delete(
    "/categories/{category_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf)],
)
async def delete_category(
    category_id: uuid.UUID, request: Request, auth: ReadyAuth, db: SessionDep
) -> None:
    category = await _load_category(db, auth.user.id, category_id)
    await audit.record(
        db,
        "tasks.category.deleted",
        actor=auth.user,
        target_type="task_category",
        target_id=category.id,
        request=request,
    )
    await db.delete(category)
    try:
        await db.commit()
    except IntegrityError as error:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="task_category_in_use"
        ) from error


# --------------------------------------------------------------------- reminders


@router.get("/reminders", response_model=list[TaskOut])
async def list_reminders(auth: ReadyAuth, db: SessionDep) -> list[TaskOut]:
    now = _now()
    rows = (
        await db.execute(
            select(Task, TaskCategory.name)
            .outerjoin(
                TaskCategory,
                (TaskCategory.id == Task.category_id)
                & (TaskCategory.user_id == Task.user_id),
            )
            .where(
                Task.user_id == auth.user.id,
                Task.status == "pending",
                Task.remind_at.is_not(None),
                Task.remind_at <= now,
            )
            .order_by(Task.remind_at)
            .limit(REMINDER_LIMIT)
        )
    ).all()
    return [task_out(task, name, now) for task, name in rows]


# ---------------------------------------------------------------------- summary


@router.get("/summary", response_model=TaskSummaryOut)
async def read_summary(auth: ReadyAuth, db: SessionDep) -> TaskSummaryOut:
    return await summarise(db, auth.user, _now())


# ------------------------------------------------------------------------- tasks


@router.get("", response_model=list[TaskOut])
async def list_tasks(
    auth: ReadyAuth,
    db: SessionDep,
    view: TaskView = "all",
    priority: TaskPriority | None = None,
    category: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> list[TaskOut]:
    return await load_tasks(
        db,
        auth.user,
        view=view,
        now=_now(),
        priority=priority,
        category_id=category,
        q=q,
        limit=limit,
    )


async def _category_name(
    db: AsyncSession, user_id: uuid.UUID, category_id: uuid.UUID | None
) -> str | None:
    if category_id is None:
        return None
    return await db.scalar(
        select(TaskCategory.name).where(
            TaskCategory.id == category_id, TaskCategory.user_id == user_id
        )
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=TaskOut,
    dependencies=[Depends(verify_csrf)],
)
async def create_task(
    payload: TaskIn, request: Request, auth: ReadyAuth, db: SessionDep
) -> TaskOut:
    category_name = None
    if payload.category_id is not None:
        category = await _load_category(db, auth.user.id, payload.category_id)
        category_name = category.name
    task = Task(
        user_id=auth.user.id,
        title=payload.title,
        notes=payload.notes,
        priority=payload.priority,
        status="pending",
        due_at=payload.due_at,
        remind_at=payload.remind_at,
        category_id=payload.category_id,
    )
    db.add(task)
    await db.flush()
    await audit.record(
        db,
        "tasks.task.created",
        actor=auth.user,
        target_type="task",
        target_id=task.id,
        request=request,
        metadata={"priority": task.priority},
    )
    await db.commit()
    return task_out(task, category_name, _now())


@router.patch(
    "/{task_id}",
    response_model=TaskOut,
    dependencies=[Depends(verify_csrf)],
)
async def update_task(
    task_id: uuid.UUID,
    payload: TaskPatchIn,
    request: Request,
    auth: ReadyAuth,
    db: SessionDep,
) -> TaskOut:
    task = await db.scalar(
        select(Task).where(Task.id == task_id, Task.user_id == auth.user.id)
    )
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="task_not_found"
        )

    fields = payload.model_fields_set
    changed: set[str] = set()
    if "title" in fields and payload.title is not None:
        if payload.title != task.title:
            task.title = payload.title
            changed.add("title")
    if "notes" in fields:
        if payload.notes != task.notes:
            task.notes = payload.notes
            changed.add("notes")
    if "priority" in fields and payload.priority is not None:
        if payload.priority != task.priority:
            task.priority = payload.priority
            changed.add("priority")
    if "due_at" in fields:
        if payload.due_at != task.due_at:
            task.due_at = payload.due_at
            changed.add("due_at")
    if "remind_at" in fields:
        if payload.remind_at != task.remind_at:
            task.remind_at = payload.remind_at
            changed.add("remind_at")
    if "category_id" in fields:
        if payload.category_id is None:
            if task.category_id is not None:
                task.category_id = None
                changed.add("category_id")
        else:
            category_id = (
                await _load_category(db, auth.user.id, payload.category_id)
            ).id
            if category_id != task.category_id:
                task.category_id = category_id
                changed.add("category_id")
    if "status" in fields and payload.status is not None and payload.status != task.status:
        task.status = payload.status
        task.completed_at = _now() if payload.status == "completed" else None
        changed.add("status")

    # A patch that changes nothing is not an update: no write, no audit row.
    if changed:
        await db.flush()
        await audit.record(
            db,
            "tasks.task.updated",
            actor=auth.user,
            target_type="task",
            target_id=task.id,
            request=request,
            metadata={"fields": sorted(changed), "status": task.status},
        )
    await db.commit()
    return task_out(
        task,
        await _category_name(db, auth.user.id, task.category_id),
        _now(),
    )


@router.delete(
    "/{task_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf)],
)
async def delete_task(
    task_id: uuid.UUID, request: Request, auth: ReadyAuth, db: SessionDep
) -> None:
    task = await db.scalar(
        select(Task).where(Task.id == task_id, Task.user_id == auth.user.id)
    )
    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="task_not_found"
        )
    await audit.record(
        db,
        "tasks.task.deleted",
        actor=auth.user,
        target_type="task",
        target_id=task.id,
        request=request,
    )
    await db.delete(task)
    await db.commit()


__all__ = ["router"]
