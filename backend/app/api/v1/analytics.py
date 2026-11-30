"""Reports: a year by month, a range by category, a trend and cumulative savings.

Every series is built from the ledger; transfers are absent by construction, so
a month's income and spending cannot be inflated by moving money between the
caller's own accounts.
"""

from __future__ import annotations

import datetime
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import ReadyAuth, SessionDep
from app.schemas.finance import (
    CategoryTotalOut,
    CategoryTotalsOut,
    MonthlyOut,
    MonthPoint,
    SavingsPoint,
)
from app.services.finance import category_totals, month_series, points_between
from app.services.money import (
    ZERO,
    month_bounds,
    quantize,
    shift_month,
    today_for,
)

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])


def _today(auth: ReadyAuth) -> datetime.date:
    return today_for(auth.user.timezone)


def _window(months: int, today: datetime.date) -> tuple[datetime.date, datetime.date]:
    end_month = today.replace(day=1)
    start = shift_month(end_month, -(months - 1))
    _, end = month_bounds(end_month)
    return start, end


@router.get("/monthly", response_model=MonthlyOut)
async def monthly(
    auth: ReadyAuth,
    db: SessionDep,
    year: Annotated[int | None, Query(ge=2000, le=2100)] = None,
) -> MonthlyOut:
    target = year or _today(auth).year
    start = datetime.date(target, 1, 1)
    end = datetime.date(target + 1, 1, 1)
    series = await month_series(db, auth.user.id, start, end)
    return MonthlyOut(year=target, months=points_between(series, start, 12))


@router.get("/trend", response_model=list[MonthPoint])
async def trend(
    auth: ReadyAuth,
    db: SessionDep,
    months: Annotated[int, Query(ge=1, le=36)] = 6,
) -> list[MonthPoint]:
    start, end = _window(months, _today(auth))
    series = await month_series(db, auth.user.id, start, end)
    return points_between(series, start, months)


@router.get("/savings", response_model=list[SavingsPoint])
async def savings_series(
    auth: ReadyAuth,
    db: SessionDep,
    months: Annotated[int, Query(ge=1, le=36)] = 12,
) -> list[SavingsPoint]:
    start, end = _window(months, _today(auth))
    series = await month_series(db, auth.user.id, start, end)
    running = ZERO
    out: list[SavingsPoint] = []
    for point in points_between(series, start, months):
        running = quantize(running + point.savings)
        out.append(
            SavingsPoint(month=point.month, savings=point.savings, cumulative=running)
        )
    return out


@router.get("/categories", response_model=CategoryTotalsOut)
async def by_category(
    auth: ReadyAuth,
    db: SessionDep,
    from_date: Annotated[datetime.date | None, Query(alias="from")] = None,
    to_date: Annotated[datetime.date | None, Query(alias="to")] = None,
    kind: Annotated[str, Query(pattern="^(income|expense)$")] = "expense",
) -> CategoryTotalsOut:
    today = _today(auth)
    start = from_date or today.replace(day=1)
    end = to_date or (month_bounds(start)[1] - datetime.timedelta(days=1))
    rows = await category_totals(
        db, auth.user.id, start, end + datetime.timedelta(days=1), kind
    )
    total = quantize(sum((row[3] for row in rows), ZERO))
    return CategoryTotalsOut(
        from_date=start,
        to_date=end,
        kind=kind,
        total=total,
        items=[
            CategoryTotalOut(
                category_id=row[0],
                name=row[1],
                kind=kind,
                color=row[2],
                total=row[3],
                share=round(float(row[3] / total), 4) if total else 0.0,
            )
            for row in rows
        ],
    )


__all__ = ["router"]
