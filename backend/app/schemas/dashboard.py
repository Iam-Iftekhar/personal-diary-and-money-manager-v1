"""The front page's single response.

A dashboard is only useful if it agrees with the modules it summarises, so each
block here is shaped by the module that owns it: money as decimal strings via
``Money``, tasks as the same ``TaskOut`` the checklist returns, entries as the
same summaries the diary lists, and bills and budgets as the finance module's
own rows. Nothing is re-derived on the client and nothing is rounded twice.
"""

from __future__ import annotations

import datetime

from pydantic import BaseModel

from app.schemas.diary import EntrySummaryOut
from app.schemas.finance import BillOut, BudgetOut, Money
from app.schemas.tasks import TaskOut


class DashboardTasksOut(BaseModel):
    """Today, counted the way the tasks module counts it."""

    today: int
    overdue: int
    completed_today: int
    due_today: list[TaskOut]


class DashboardMoneyOut(BaseModel):
    """The current month, read back from the finance module's own figures.

    Only the four figures the front page shows. The money screen's own response
    carries the month name and available credit; repeating them here would be a
    second place to keep them right.
    """

    income: Money
    expense: Money
    savings: Money
    balance: Money


class DashboardOut(BaseModel):
    local_date: datetime.date
    local_hour: int
    timezone: str
    currency: str
    tasks: DashboardTasksOut
    entries: list[EntrySummaryOut]
    money: DashboardMoneyOut
    budgets: list[BudgetOut]
    bills: list[BillOut]


__all__ = ["DashboardMoneyOut", "DashboardOut", "DashboardTasksOut"]
