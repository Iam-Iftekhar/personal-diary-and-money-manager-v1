"""Money arithmetic and month windows.

Everything here deals in ``Decimal`` and dates; no float ever touches an amount.
The browser can parse the strings this module formats into integer minor units,
which keeps the same guarantee on the other side of the wire.
"""

from __future__ import annotations

import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


class MonthError(ValueError):
    """The month is not a calendar month."""


def quantize(value: Decimal) -> Decimal:
    return value.quantize(CENT)


def today_for(timezone: str) -> datetime.date:
    try:
        return datetime.datetime.now(ZoneInfo(timezone)).date()
    except (KeyError, ValueError):
        return datetime.datetime.now(datetime.UTC).date()


def parse_month(value: str | None, *, today: datetime.date) -> datetime.date:
    """``"2026-11"`` → ``date(2026, 11, 1)``; empty means the current month."""
    if not value:
        return today.replace(day=1)
    try:
        return datetime.datetime.strptime(value, "%Y-%m").date().replace(day=1)
    except ValueError as error:
        raise MonthError("invalid_month") from error


def month_bounds(start: datetime.date) -> tuple[datetime.date, datetime.date]:
    first = start.replace(day=1)
    if first.month == 12:
        return first, first.replace(year=first.year + 1, month=1)
    return first, first.replace(month=first.month + 1)


def shift_month(day: datetime.date, delta: int) -> datetime.date:
    index = day.year * 12 + (day.month - 1) + delta
    return datetime.date(index // 12, index % 12 + 1, 1)


def month_key(day: datetime.date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def add_months(day: datetime.date, months: int) -> datetime.date:
    """Step a date by whole months, clamping to the last day of the target month.

    31 January + 1 month is 28/29 February, never 3 March; 29 February + 1 year
    is 28 February. This is what makes monthly recurrence deterministic.
    """
    index = day.year * 12 + (day.month - 1) + months
    year, month_index = divmod(index, 12)
    month = month_index + 1
    if month == 12:
        last = 31
    else:
        last = (datetime.date(year, month + 1, 1) - datetime.timedelta(days=1)).day
    return datetime.date(year, month, min(day.day, last))


def last_day(day: datetime.date) -> datetime.date:
    return month_bounds(day)[1] - datetime.timedelta(days=1)


def savings(income: Decimal, expense: Decimal) -> Decimal:
    return quantize(income - expense)
