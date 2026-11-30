"""Recurring rules: deterministic dates, one transaction per occurrence.

The whole design is the ``recurring_occurrences`` unique key. A tick first
*claims* a scheduled date by inserting its occurrence row with
``ON CONFLICT DO NOTHING``, and only then writes the transaction in the same
database transaction. Two workers racing the same date therefore produce one
transaction, a crash rolls both back, and a replay recomputes the same dates
from ``starts_on`` rather than from a mutated cursor.

Dates are computed forwards from ``starts_on`` and clamp to the end of the
month, so 31 January monthly is 28/29 February and then 31 March — never a
spill into the following month. Catch-up is bounded per rule per run; the rest
is carried to the next tick and anything generated more than a day late is
marked ``generated_late`` so the interface can say so instead of quietly
back-filling.
"""

from __future__ import annotations

import datetime
import uuid
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Account,
    Category,
    RecurringOccurrence,
    RecurringRule,
    Transaction,
    User,
)
from app.services import audit
from app.services.money import add_months, month_key, today_for

MAX_PER_RUN = 366
LOCK_KEY = 728_117


@dataclass(slots=True)
class Generation:
    generated: int = 0
    late: int = 0
    errors: list[dict[str, str]] = field(default_factory=list)


def nth_date(rule: RecurringRule, index: int) -> datetime.date:
    step = index * rule.interval_count
    if rule.frequency == "daily":
        return rule.starts_on + datetime.timedelta(days=step)
    if rule.frequency == "weekly":
        return rule.starts_on + datetime.timedelta(days=step * 7)
    if rule.frequency == "monthly":
        return add_months(rule.starts_on, step)
    return add_months(rule.starts_on, step * 12)


def _index_on_or_after(rule: RecurringRule, day: datetime.date) -> int:
    if day <= rule.starts_on:
        return 0
    span = (day - rule.starts_on).days
    if rule.frequency == "daily":
        guess = span // rule.interval_count
    elif rule.frequency == "weekly":
        guess = span // (7 * rule.interval_count)
    else:
        months = (day.year - rule.starts_on.year) * 12 + day.month - rule.starts_on.month
        months_per_step = rule.interval_count * (12 if rule.frequency == "yearly" else 1)
        guess = months // months_per_step
    while guess > 0 and nth_date(rule, guess - 1) >= day:
        guess -= 1
    while nth_date(rule, guess) < day:
        guess += 1
    return guess


def due_dates(
    rule: RecurringRule,
    *,
    today: datetime.date,
    after: datetime.date | None,
    limit: int = MAX_PER_RUN,
) -> list[datetime.date]:
    """Scheduled dates that still need a row, oldest first."""
    if rule.ends_on is not None and rule.ends_on < rule.starts_on:
        return []
    last = today if rule.ends_on is None else min(today, rule.ends_on)
    if last < rule.starts_on:
        return []
    start_from = max(after or rule.starts_on, rule.starts_on)
    index = _index_on_or_after(rule, start_from)
    dates: list[datetime.date] = []
    while len(dates) < limit:
        day = nth_date(rule, index)
        if day > last:
            break
        dates.append(day)
        index += 1
    return dates


def next_due(rule: RecurringRule, *, after: datetime.date) -> datetime.date | None:
    if rule.ends_on is not None and rule.ends_on < after:
        return None
    index = _index_on_or_after(rule, after)
    day = nth_date(rule, index)
    if rule.ends_on is not None and day > rule.ends_on:
        return None
    return day


async def _audit_error(db: AsyncSession, rule: RecurringRule, reason: str) -> None:
    rule.last_error = reason
    rule.last_error_at = datetime.datetime.now(datetime.UTC)
    await audit.record(
        db,
        "finance.recurring.failed",
        actor_role="system",
        target_type="recurring_rule",
        target_id=rule.id,
        metadata={"reason": reason},
    )


async def generate_due(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    today: datetime.date,
    limit: int = MAX_PER_RUN,
) -> Generation:
    result = Generation()
    rules = list(
        await db.scalars(
            select(RecurringRule)
            .where(
                RecurringRule.user_id == user_id,
                RecurringRule.is_active.is_(True),
                RecurringRule.archived_at.is_(None),
            )
            .order_by(RecurringRule.starts_on)
            .with_for_update(skip_locked=True)
        )
    )
    accounts = {
        row.id: row
        for row in await db.scalars(select(Account).where(Account.user_id == user_id))
    }
    categories = {
        row.id: row
        for row in await db.scalars(select(Category).where(Category.user_id == user_id))
    }

    for rule in rules:
        account = accounts.get(rule.account_id)
        category = categories.get(rule.category_id)
        reason: str | None = None
        if account is None or category is None:
            reason = "rule_reference_missing"
        elif account.is_archived:
            reason = "account_archived"
        elif category.is_archived:
            reason = "category_archived"
        elif category.kind != rule.kind:
            reason = "category_kind_mismatch"
        if reason is not None:
            await _audit_error(db, rule, reason)
            result.errors.append({"rule_id": str(rule.id), "reason": reason})
            continue

        last_row = await db.scalar(
            select(func.max(RecurringOccurrence.occurrence_on)).where(
                RecurringOccurrence.rule_id == rule.id
            )
        )
        after = None if last_row is None else last_row + datetime.timedelta(days=1)
        generated_here = 0
        for day in due_dates(rule, today=today, after=after, limit=limit):
            late = (today - day).days > 1
            claimed = await db.execute(
                pg_insert(RecurringOccurrence)
                .values(
                    rule_id=rule.id,
                    user_id=user_id,
                    occurrence_on=day,
                    generated_late=late,
                )
                .on_conflict_do_nothing(
                    index_elements=["rule_id", "occurrence_on"]
                )
                .returning(RecurringOccurrence.id)
            )
            occurrence_id = claimed.scalar_one_or_none()
            if occurrence_id is None:
                continue

            transaction = Transaction(
                user_id=user_id,
                account_id=rule.account_id,
                category_id=rule.category_id,
                kind=rule.kind,
                currency=rule.currency,
                amount=Decimal(rule.amount),
                occurred_on=day,
                description=rule.description,
                payment_method=rule.payment_method,
                recurring_rule_id=rule.id,
            )
            db.add(transaction)
            await db.flush()
            await db.execute(
                update(RecurringOccurrence)
                .where(RecurringOccurrence.id == occurrence_id)
                .values(transaction_id=transaction.id)
            )
            generated_here += 1
            result.generated += 1
            if late:
                result.late += 1

        if generated_here:
            rule.last_error = None
            rule.last_error_at = None

    return result


async def tick(db: AsyncSession, *, today: datetime.date | None = None) -> Generation:
    """One run across every user with an active rule.

    "Today" is each user's own calendar day unless a date is passed (tests pin
    it). The advisory lock makes a second runner wait rather than duplicate work;
    the per-date unique key is still the actual guarantee.
    """
    locked = await db.scalar(select(func.pg_try_advisory_lock(LOCK_KEY)))
    if not locked:
        return Generation()
    total = Generation()
    try:
        rows = await db.execute(
            select(User.id, User.timezone).where(
                User.id.in_(
                    select(RecurringRule.user_id).where(
                        RecurringRule.is_active.is_(True)
                    )
                )
            )
        )
        for user_id, timezone in rows.all():
            when = today or today_for(timezone)
            result = await generate_due(db, user_id=user_id, today=when)
            total.generated += result.generated
            total.late += result.late
            total.errors.extend(result.errors)
            if result.generated:
                await audit.record(
                    db,
                    "finance.recurring.generated",
                    actor_role="system",
                    metadata={
                        "count": result.generated,
                        "late": result.late,
                        "month": month_key(when),
                    },
                )
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    finally:
        await db.execute(select(func.pg_advisory_unlock(LOCK_KEY)))
    return total
