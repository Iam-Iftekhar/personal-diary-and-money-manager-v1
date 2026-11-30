"""Every finance figure, derived from rows.

Nothing here caches or stores a balance: the account balance is
``opening_balance + Σincome − Σexpense + Σtransfers_in − Σtransfers_out``, and
every screen and report reads it back from that rule. A card is not a special
case — its opening balance is negative — so net worth is a plain sum.

Aggregates group by currency and refuse to add two currencies together
(:class:`CurrencyMix`) even though the v1 checks make that impossible, so the
day the check is relaxed the mistake surfaces as an error rather than a total.
"""

from __future__ import annotations

import datetime
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Account, Bill, Budget, Category, Transaction
from app.schemas.finance import BillOut, BudgetOut, MonthFigures, MonthPoint, OverviewOut
from app.services.money import ZERO, month_bounds, month_key, quantize, savings, shift_month

BALANCE_SQL = text(
    """
    SELECT a.id,
           a.opening_balance
           + COALESCE((SELECT SUM(CASE WHEN t.kind = 'income' THEN t.amount ELSE -t.amount END)
                         FROM transactions t
                        WHERE t.account_id = a.id AND t.user_id = :user_id), 0)
           + COALESCE((SELECT SUM(tr.amount) FROM transfers tr
                        WHERE tr.to_account_id = a.id AND tr.user_id = :user_id), 0)
           - COALESCE((SELECT SUM(tr.amount) FROM transfers tr
                        WHERE tr.from_account_id = a.id AND tr.user_id = :user_id), 0)
      FROM accounts a
     WHERE a.user_id = :user_id
    """
)


class CurrencyMix(ValueError):
    """A total would have had to add two currencies."""


@dataclass(slots=True)
class Totals:
    income: Decimal = ZERO
    expense: Decimal = ZERO

    @property
    def figures(self) -> MonthFigures:
        return MonthFigures(
            income=self.income,
            expense=self.expense,
            savings=savings(self.income, self.expense),
        )


async def account_balances(
    db: AsyncSession, user_id: uuid.UUID
) -> dict[uuid.UUID, Decimal]:
    rows = await db.execute(BALANCE_SQL, {"user_id": user_id})
    return {row[0]: quantize(row[1]) for row in rows.all()}


async def card_credit(
    db: AsyncSession, user_id: uuid.UUID, balances: dict[uuid.UUID, Decimal]
) -> Decimal:
    """Available credit across cards: limit plus the (negative) balance."""
    rows = await db.execute(
        select(Account.id, Account.credit_limit).where(
            Account.user_id == user_id,
            Account.kind == "card",
            Account.credit_limit.is_not(None),
        )
    )
    total = ZERO
    for account_id, limit in rows.all():
        if limit is None:
            continue
        total += limit + balances.get(account_id, ZERO)
    return quantize(total)


def _single_currency(buckets: set[str]) -> None:
    if len(buckets) > 1:
        raise CurrencyMix("currency_mix_detected")


async def month_totals(
    db: AsyncSession, user_id: uuid.UUID, start: datetime.date, end: datetime.date
) -> Totals:
    rows = await db.execute(
        select(Transaction.currency, Transaction.kind, func.sum(Transaction.amount))
        .where(
            Transaction.user_id == user_id,
            Transaction.occurred_on >= start,
            Transaction.occurred_on < end,
        )
        .group_by(Transaction.currency, Transaction.kind)
    )
    totals = Totals()
    currencies: set[str] = set()
    for currency, kind, total in rows.all():
        currencies.add(currency)
        if kind == "income":
            totals.income = quantize(total)
        else:
            totals.expense = quantize(total)
    _single_currency(currencies)
    return totals


async def expenses_by_category(
    db: AsyncSession, user_id: uuid.UUID, start: datetime.date, end: datetime.date
) -> dict[uuid.UUID, Decimal]:
    rows = await db.execute(
        select(Transaction.category_id, func.sum(Transaction.amount))
        .where(
            Transaction.user_id == user_id,
            Transaction.kind == "expense",
            Transaction.occurred_on >= start,
            Transaction.occurred_on < end,
        )
        .group_by(Transaction.category_id)
    )
    return {row[0]: quantize(row[1]) for row in rows.all()}


async def budget_progress(
    db: AsyncSession, user_id: uuid.UUID, month_start: datetime.date
) -> list[BudgetOut]:
    start, end = month_bounds(month_start)
    spend = await expenses_by_category(db, user_id, start, end)
    total_spend = quantize(sum(spend.values(), ZERO))
    rows = await db.execute(
        select(Budget, Category.name)
        .outerjoin(
            Category,
            and_(Category.id == Budget.category_id, Category.user_id == Budget.user_id),
        )
        .where(Budget.user_id == user_id, Budget.period_month == start)
        .order_by(Category.name.nullsfirst(), Budget.created_at)
    )
    out: list[BudgetOut] = []
    for budget, category_name in rows.all():
        spent = (
            total_spend
            if budget.category_id is None
            else spend.get(budget.category_id, ZERO)
        )
        limit = quantize(budget.amount_limit)
        ratio = float(spent / limit) if limit else 0.0
        state = "over" if spent >= limit else "near" if ratio >= 0.75 else "under"
        out.append(
            BudgetOut(
                id=budget.id,
                period_month=budget.period_month,
                category_id=budget.category_id,
                category_name=category_name,
                amount_limit=limit,
                spent=spent,
                remaining=quantize(limit - spent),
                ratio=round(ratio, 4),
                state=state,
            )
        )
    return out


async def overview(
    db: AsyncSession,
    user_id: uuid.UUID,
    month_start: datetime.date,
    *,
    currency: str,
) -> OverviewOut:
    start, end = month_bounds(month_start)
    previous_start = shift_month(start, -1)
    previous_end = start

    current = await month_totals(db, user_id, start, end)
    previous = await month_totals(db, user_id, previous_start, previous_end)
    progress = await budget_progress(db, user_id, start)

    budget_total = quantize(sum((row.amount_limit for row in progress), ZERO))
    budget_spent = quantize(sum((row.spent for row in progress), ZERO))
    if any(row.category_id is None for row in progress):
        # An overall budget already covers the whole month; counting its
        # categories again would report the same spending twice.
        unbudgeted = ZERO
    else:
        unbudgeted = quantize(current.expense - budget_spent)

    balances = await account_balances(db, user_id)
    return OverviewOut(
        month=month_key(start),
        currency=currency,
        balance=quantize(sum(balances.values(), ZERO)),
        available_credit=await card_credit(db, user_id, balances),
        current=current.figures,
        previous=previous.figures,
        unbudgeted_spend=unbudgeted,
        budget_total=budget_total,
        budget_spent=budget_spent,
    )


async def month_series(
    db: AsyncSession, user_id: uuid.UUID, start: datetime.date, end: datetime.date
) -> dict[datetime.date, Totals]:
    """Income and expense per calendar month, keyed by the first of the month."""
    bucket = func.date_trunc("month", Transaction.occurred_on)
    rows = await db.execute(
        select(bucket, Transaction.currency, Transaction.kind, func.sum(Transaction.amount))
        .where(
            Transaction.user_id == user_id,
            Transaction.occurred_on >= start,
            Transaction.occurred_on < end,
        )
        .group_by(bucket, Transaction.currency, Transaction.kind)
    )
    series: dict[datetime.date, Totals] = {}
    currencies: set[str] = set()
    for month, currency, kind, total in rows.all():
        currencies.add(currency)
        key = month.date() if isinstance(month, datetime.datetime) else month
        entry = series.setdefault(key, Totals())
        if kind == "income":
            entry.income = quantize(total)
        else:
            entry.expense = quantize(total)
    _single_currency(currencies)
    return series


def points_between(
    series: dict[datetime.date, Totals], start: datetime.date, count: int
) -> list[MonthPoint]:
    points: list[MonthPoint] = []
    for offset in range(count):
        key = shift_month(start, offset)
        totals = series.get(key, Totals())
        points.append(
            MonthPoint(
                month=month_key(key),
                income=totals.income,
                expense=totals.expense,
                savings=savings(totals.income, totals.expense),
            )
        )
    return points


def bill_out(bill: Bill, category_name: str | None, today: datetime.date) -> BillOut:
    return BillOut(
        id=bill.id,
        name=bill.name,
        amount=quantize(bill.amount),
        due_on=bill.due_on,
        category_id=bill.category_id,
        category_name=category_name,
        is_paid=bill.is_paid,
        paid_transaction_id=bill.paid_transaction_id,
        overdue=not bill.is_paid and bill.due_on < today,
        due_in_days=(bill.due_on - today).days,
        notes=bill.notes,
    )


async def upcoming_bills(
    db: AsyncSession,
    user_id: uuid.UUID,
    today: datetime.date,
    *,
    days: int = 30,
    include_paid: bool = False,
    limit: int | None = None,
) -> list[BillOut]:
    """Bills falling due within ``days``, soonest first.

    One definition for the bills screen and the dashboard, so the short list on
    the front page is drawn from exactly the rows the finance module shows.
    """
    conditions: list[Any] = [Bill.user_id == user_id]
    if not include_paid:
        conditions.append(Bill.is_paid.is_(False))
    conditions.append(Bill.due_on <= today + datetime.timedelta(days=days))
    statement = (
        select(Bill, Category.name)
        .outerjoin(
            Category,
            and_(Category.id == Bill.category_id, Category.user_id == Bill.user_id),
        )
        .where(*conditions)
        .order_by(Bill.due_on, Bill.created_at)
    )
    if limit is not None:
        statement = statement.limit(limit)
    rows = (await db.execute(statement)).all()
    return [bill_out(bill, name, today) for bill, name in rows]


async def category_totals(
    db: AsyncSession,
    user_id: uuid.UUID,
    start: datetime.date,
    end: datetime.date,
    kind: str,
) -> list[tuple[uuid.UUID, str, str | None, Decimal]]:
    total = func.sum(Transaction.amount)
    rows = await db.execute(
        select(Category.id, Category.name, Category.color, total)
        .join(
            Category,
            and_(
                Category.id == Transaction.category_id,
                Category.user_id == Transaction.user_id,
            ),
        )
        .where(
            Transaction.user_id == user_id,
            Transaction.kind == kind,
            Transaction.occurred_on >= start,
            Transaction.occurred_on < end,
        )
        .group_by(Category.id, Category.name, Category.color)
        .order_by(total.desc())
    )
    return [(row[0], row[1], row[2], quantize(row[3])) for row in rows.all()]
