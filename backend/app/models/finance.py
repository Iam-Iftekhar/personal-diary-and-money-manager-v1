"""ORM mappings for money: accounts, categories, ledger, budgets and rules.

Two rules from the architecture are held here rather than in the service layer,
because SQLAlchemy must be able to express them:

* no balance is ever stored — every figure is derived from ``opening_balance``,
  the ledger and the transfer legs;
* a card's debt is a negative opening balance, so a card needs no special case
  in any query.

The tables come from the Phase 1 baseline migration; no DDL is generated.
"""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

UUID_PK = Uuid(as_uuid=True)
TIMESTAMP = DateTime(timezone=True)

ACCOUNT_KIND = ENUM(
    "cash", "bank", "mobile_wallet", "card", name="account_kind", create_type=False
)
TX_KIND = ENUM("income", "expense", name="tx_kind", create_type=False)
PAYMENT_METHOD = ENUM(
    "cash",
    "card",
    "bank_transfer",
    "mobile_wallet",
    "other",
    name="payment_method",
    create_type=False,
)
RECURRENCE_FREQUENCY = ENUM(
    "daily", "weekly", "monthly", "yearly", name="recurrence_frequency", create_type=False
)

MONEY = Numeric(14, 2)


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="accounts_id_user_unique"),
        UniqueConstraint("id", "user_id", "currency", name="accounts_id_user_currency_unique"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(ACCOUNT_KIND, server_default=text("'cash'"))
    currency: Mapped[str] = mapped_column(String(3), server_default=text("'BDT'"))
    opening_balance: Mapped[Decimal] = mapped_column(MONEY, server_default=text("0"))
    credit_limit: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    is_archived: Mapped[bool] = mapped_column(server_default=text("false"))
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())
    updated_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="categories_id_user_unique"),
        UniqueConstraint("id", "user_id", "kind", name="categories_id_user_kind_unique"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(TX_KIND)
    color: Mapped[str | None] = mapped_column(String(16), nullable=True)
    icon: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_archived: Mapped[bool] = mapped_column(server_default=text("false"))
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())
    updated_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="transactions_id_user_unique"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    account_id: Mapped[uuid.UUID] = mapped_column(UUID_PK)
    category_id: Mapped[uuid.UUID] = mapped_column(UUID_PK)
    kind: Mapped[str] = mapped_column(TX_KIND)
    currency: Mapped[str] = mapped_column(String(3), server_default=text("'BDT'"))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    occurred_on: Mapped[datetime.date] = mapped_column(Date)
    description: Mapped[str] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    payment_method: Mapped[str | None] = mapped_column(PAYMENT_METHOD, nullable=True)
    recurring_rule_id: Mapped[uuid.UUID | None] = mapped_column(UUID_PK, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())
    updated_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())


class Transfer(Base):
    __tablename__ = "transfers"
    __table_args__ = (UniqueConstraint("id", "user_id", name="transfers_id_user_unique"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    from_account_id: Mapped[uuid.UUID] = mapped_column(UUID_PK)
    to_account_id: Mapped[uuid.UUID] = mapped_column(UUID_PK)
    currency: Mapped[str] = mapped_column(String(3), server_default=text("'BDT'"))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    occurred_on: Mapped[datetime.date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())
    updated_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())


class Budget(Base):
    __tablename__ = "budgets"
    __table_args__ = (UniqueConstraint("id", "user_id", name="budgets_id_user_unique"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    period_month: Mapped[datetime.date] = mapped_column(Date)
    category_id: Mapped[uuid.UUID | None] = mapped_column(UUID_PK, nullable=True)
    kind: Mapped[str] = mapped_column(TX_KIND, server_default=text("'expense'"))
    amount_limit: Mapped[Decimal] = mapped_column(MONEY)
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())
    updated_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())


class Bill(Base):
    __tablename__ = "bills"
    __table_args__ = (UniqueConstraint("id", "user_id", name="bills_id_user_unique"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(120))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    due_on: Mapped[datetime.date] = mapped_column(Date)
    category_id: Mapped[uuid.UUID | None] = mapped_column(UUID_PK, nullable=True)
    is_paid: Mapped[bool] = mapped_column(server_default=text("false"))
    paid_transaction_id: Mapped[uuid.UUID | None] = mapped_column(UUID_PK, nullable=True)
    recurring_rule_id: Mapped[uuid.UUID | None] = mapped_column(UUID_PK, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())
    updated_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())


class RecurringRule(Base):
    __tablename__ = "recurring_rules"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="recurring_rules_id_user_unique"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(TX_KIND)
    frequency: Mapped[str] = mapped_column(RECURRENCE_FREQUENCY)
    interval_count: Mapped[int] = mapped_column(SmallInteger, server_default=text("1"))
    starts_on: Mapped[datetime.date] = mapped_column(Date)
    ends_on: Mapped[datetime.date | None] = mapped_column(Date, nullable=True)
    account_id: Mapped[uuid.UUID] = mapped_column(UUID_PK)
    category_id: Mapped[uuid.UUID] = mapped_column(UUID_PK)
    currency: Mapped[str] = mapped_column(String(3), server_default=text("'BDT'"))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    description: Mapped[str] = mapped_column(String(200))
    payment_method: Mapped[str | None] = mapped_column(PAYMENT_METHOD, nullable=True)
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))
    archived_at: Mapped[datetime.datetime | None] = mapped_column(TIMESTAMP, nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(200), nullable=True)
    last_error_at: Mapped[datetime.datetime | None] = mapped_column(TIMESTAMP, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())
    updated_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())


class RecurringOccurrence(Base):
    __tablename__ = "recurring_occurrences"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, primary_key=True, server_default=text("gen_random_uuid()")
    )
    rule_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("recurring_rules.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID_PK, ForeignKey("users.id", ondelete="CASCADE")
    )
    occurrence_on: Mapped[datetime.date] = mapped_column(Date)
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(UUID_PK, nullable=True)
    generated_late: Mapped[bool] = mapped_column(server_default=text("false"))
    created_at: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, server_default=func.now())

__all__ = [
    "Account",
    "Bill",
    "Budget",
    "Category",
    "RecurringOccurrence",
    "RecurringRule",
    "Transaction",
    "Transfer",
]
