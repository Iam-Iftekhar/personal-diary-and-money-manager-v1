"""Starter data for a new account.

A first-run notebook should be usable, not empty: one cash account, one bank
account, a small, editable set of money categories and one task category.
Nothing here is pretend activity — there are no transactions, entries or tasks.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Account, Category, TaskCategory, User

STARTER_ACCOUNTS: tuple[tuple[str, str], ...] = (
    ("Cash", "cash"),
    ("Bank", "bank"),
)

STARTER_EXPENSE_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("Groceries", "#5F7A62"),
    ("Transport", "#1F5459"),
    ("Home", "#A4663A"),
    ("Health", "#A33A32"),
    ("Eating out", "#8C8272"),
    ("Bills", "#6F6A5F"),
)

STARTER_INCOME_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("Salary", "#5F7A62"),
    ("Freelance", "#1F5459"),
    ("Other income", "#8C8272"),
)

STARTER_TASK_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("Personal", "#5F7A62"),
)


async def seed_new_user(db: AsyncSession, user: User) -> None:
    for name, kind in STARTER_ACCOUNTS:
        db.add(Account(user_id=user.id, name=name, kind=kind, currency=user.currency))
    for name, colour in STARTER_EXPENSE_CATEGORIES:
        db.add(Category(user_id=user.id, name=name, kind="expense", color=colour))
    for name, colour in STARTER_INCOME_CATEGORIES:
        db.add(Category(user_id=user.id, name=name, kind="income", color=colour))
    for name, colour in STARTER_TASK_CATEGORIES:
        db.add(TaskCategory(user_id=user.id, name=name, color=colour))
    await db.flush()
