"""The front page, assembled from the modules that own each figure.

Nothing is computed twice. Money comes from :func:`app.services.finance.overview`,
the day's tasks from the tasks views and their summary, recent entries from the
diary summaries, and the bill list from the same query the finance screen uses.
A front page that disagreed with the module it is summarising would be worse
than no front page, so this module only chooses *what* to show, never how to
add it up.
"""

from __future__ import annotations

import datetime
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DiaryEntry, User
from app.schemas.dashboard import DashboardMoneyOut, DashboardOut, DashboardTasksOut
from app.schemas.diary import EntrySummaryOut
from app.services import finance
from app.services import tasks as task_service
from app.services.diary import entry_summary, tags_by_entry
from app.services.finance import upcoming_bills

RECENT_ENTRIES = 3
TOP_BUDGETS = 3
UPCOMING_BILLS = 5
UPCOMING_DAYS = 45
TODAY_LIMIT = 5


async def _recent_entries(
    db: AsyncSession, user_id: uuid.UUID
) -> list[EntrySummaryOut]:
    # Newest by the day the page is about, and deliberately without the diary
    # list's pinned-first order: a pinned page from last month is not what was
    # "recently written". The list itself keeps its own order.
    rows = list(
        await db.scalars(
            select(DiaryEntry)
            .where(
                DiaryEntry.user_id == user_id,
                DiaryEntry.is_archived.is_(False),
            )
            .order_by(DiaryEntry.entry_date.desc(), DiaryEntry.id.desc())
            .limit(RECENT_ENTRIES)
        )
    )
    tags = await tags_by_entry(db, user_id, [entry.id for entry in rows])
    return [entry_summary(entry, tags.get(entry.id, [])) for entry in rows]


async def build(
    db: AsyncSession, user: User, *, now: datetime.datetime
) -> DashboardOut:
    zone = task_service.zone_for(user.timezone)
    today = task_service.local_date(now, zone)
    month_start = today.replace(day=1)

    summary = await task_service.summarise(db, user, now)
    due_today = await task_service.load_tasks(
        db, user, view="today", now=now, limit=TODAY_LIMIT
    )
    figures = await finance.overview(db, user.id, month_start, currency=user.currency)
    budgets = await finance.budget_progress(db, user.id, month_start)
    bills = await upcoming_bills(
        db, user.id, today, days=UPCOMING_DAYS, limit=UPCOMING_BILLS
    )

    # The budgets worth showing first are the ones closest to their limit.
    pressed = sorted(
        budgets, key=lambda row: (-row.ratio, row.category_name or "")
    )[:TOP_BUDGETS]
    return DashboardOut(
        local_date=today,
        local_hour=now.astimezone(zone).hour,
        timezone=user.timezone,
        currency=user.currency,
        tasks=DashboardTasksOut(
            today=summary.today,
            overdue=summary.overdue,
            completed_today=summary.completed_today,
            due_today=due_today,
        ),
        entries=await _recent_entries(db, user.id),
        money=DashboardMoneyOut(
            income=figures.current.income,
            expense=figures.current.expense,
            savings=figures.current.savings,
            balance=figures.balance,
        ),
        budgets=pressed,
        bills=bills,
    )


__all__ = ["build"]
