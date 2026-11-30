"""Request and response models for money.

Money crosses the wire as a decimal **string** (``"1250.00"``), never a float:
the browser parses it into integer minor units, and the server never sees a
binary approximation of an amount. ``Money`` and ``PositiveMoney`` carry both
the database's precision (14,2) and that serialisation, so a route cannot
accidentally return ``1250.0``.
"""

from __future__ import annotations

import datetime
import uuid
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, field_validator, model_validator

AccountKind = Literal["cash", "bank", "mobile_wallet", "card"]
TxKind = Literal["income", "expense"]
Frequency = Literal["daily", "weekly", "monthly", "yearly"]
PaymentMethod = Literal["cash", "card", "bank_transfer", "mobile_wallet", "other"]


def _as_string(value: Decimal) -> str:
    return f"{value:.2f}"


Money = Annotated[
    Decimal,
    Field(max_digits=14, decimal_places=2),
    PlainSerializer(_as_string, return_type=str),
]
PositiveMoney = Annotated[
    Decimal,
    Field(gt=0, max_digits=14, decimal_places=2),
    PlainSerializer(_as_string, return_type=str),
]

STRICT = ConfigDict(extra="forbid")


class AccountIn(BaseModel):
    model_config = STRICT

    name: str = Field(min_length=1, max_length=60)
    kind: AccountKind = "cash"
    opening_balance: Money = Decimal("0.00")
    credit_limit: PositiveMoney | None = None
    is_archived: bool = False

    @field_validator("name")
    @classmethod
    def _clean(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Give the account a name")
        return cleaned

    @model_validator(mode="after")
    def _credit_limit_belongs_to_cards(self) -> AccountIn:
        if self.kind != "card" and self.credit_limit is not None:
            raise ValueError("credit_limit_only_for_cards")
        return self


class AccountPatchIn(BaseModel):
    model_config = STRICT

    name: str | None = Field(default=None, min_length=1, max_length=60)
    opening_balance: Money | None = None
    credit_limit: PositiveMoney | None = None
    is_archived: bool | None = None
    clear_credit_limit: bool = False

    @field_validator("name")
    @classmethod
    def _clean(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Give the account a name")
        return cleaned


class AccountOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: str
    currency: str
    opening_balance: Money
    credit_limit: Money | None
    balance: Money
    available_credit: Money | None
    is_archived: bool
    created_at: datetime.datetime


class CategoryIn(BaseModel):
    model_config = STRICT

    name: str = Field(min_length=1, max_length=60)
    kind: TxKind
    color: str | None = Field(default=None, max_length=16)
    is_archived: bool = False

    @field_validator("name")
    @classmethod
    def _clean(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Give the category a name")
        return cleaned


class CategoryPatchIn(BaseModel):
    model_config = STRICT

    name: str | None = Field(default=None, min_length=1, max_length=60)
    color: str | None = Field(default=None, max_length=16)
    is_archived: bool | None = None


class CategoryOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: str
    color: str | None
    is_archived: bool


class TransactionIn(BaseModel):
    model_config = STRICT

    account_id: uuid.UUID
    category_id: uuid.UUID
    kind: TxKind
    amount: PositiveMoney
    occurred_on: datetime.date
    description: str = Field(min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=4000)
    payment_method: PaymentMethod | None = None

    @field_validator("description")
    @classmethod
    def _clean(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Say what the money was for")
        return cleaned

    @field_validator("occurred_on")
    @classmethod
    def _plausible_day(cls, value: datetime.date) -> datetime.date:
        if value.year < 2000 or value.year > 2100:
            raise ValueError("Date out of range")
        return value


class TransactionOut(BaseModel):
    id: uuid.UUID
    account_id: uuid.UUID
    account_name: str
    category_id: uuid.UUID
    category_name: str
    kind: str
    amount: Money
    occurred_on: datetime.date
    description: str
    notes: str | None
    payment_method: str | None
    recurring_rule_id: uuid.UUID | None
    created_at: datetime.datetime


class TransactionListOut(BaseModel):
    items: list[TransactionOut]
    next_cursor: str | None


class TransferIn(BaseModel):
    model_config = STRICT

    from_account_id: uuid.UUID
    to_account_id: uuid.UUID
    amount: PositiveMoney
    occurred_on: datetime.date
    note: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _distinct(self) -> TransferIn:
        if self.from_account_id == self.to_account_id:
            raise ValueError("same_account")
        return self


class TransferOut(BaseModel):
    id: uuid.UUID
    from_account_id: uuid.UUID
    from_account_name: str
    to_account_id: uuid.UUID
    to_account_name: str
    amount: Money
    occurred_on: datetime.date
    note: str | None
    created_at: datetime.datetime


class BudgetIn(BaseModel):
    model_config = STRICT

    period_month: datetime.date
    category_id: uuid.UUID | None = None
    amount_limit: PositiveMoney

    @field_validator("period_month")
    @classmethod
    def _first_of_month(cls, value: datetime.date) -> datetime.date:
        if value.day != 1:
            raise ValueError("period_month must be the first day of a month")
        return value


class BudgetOut(BaseModel):
    id: uuid.UUID
    period_month: datetime.date
    category_id: uuid.UUID | None
    category_name: str | None
    amount_limit: Money
    spent: Money
    remaining: Money
    ratio: float
    state: Literal["under", "near", "over"]


class BillIn(BaseModel):
    model_config = STRICT

    name: str = Field(min_length=1, max_length=120)
    amount: PositiveMoney
    due_on: datetime.date
    category_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=4000)

    @field_validator("name")
    @classmethod
    def _clean(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Give the bill a name")
        return cleaned


class BillOut(BaseModel):
    id: uuid.UUID
    name: str
    amount: Money
    due_on: datetime.date
    category_id: uuid.UUID | None
    category_name: str | None
    is_paid: bool
    paid_transaction_id: uuid.UUID | None
    overdue: bool
    due_in_days: int
    notes: str | None


class BillPayIn(BaseModel):
    model_config = STRICT

    account_id: uuid.UUID
    category_id: uuid.UUID | None = None
    paid_on: datetime.date | None = None


class RecurringIn(BaseModel):
    model_config = STRICT

    kind: TxKind
    frequency: Frequency
    interval_count: int = Field(default=1, ge=1, le=60)
    starts_on: datetime.date
    ends_on: datetime.date | None = None
    account_id: uuid.UUID
    category_id: uuid.UUID
    amount: PositiveMoney
    description: str = Field(min_length=1, max_length=200)
    payment_method: PaymentMethod | None = None
    is_active: bool = True

    @model_validator(mode="after")
    def _window(self) -> RecurringIn:
        if self.ends_on is not None and self.ends_on < self.starts_on:
            raise ValueError("ends_before_start")
        return self


class RecurringPatchIn(BaseModel):
    model_config = STRICT

    amount: PositiveMoney | None = None
    description: str | None = Field(default=None, min_length=1, max_length=200)
    account_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    ends_on: datetime.date | None = None
    is_active: bool | None = None


class RecurringOut(BaseModel):
    id: uuid.UUID
    kind: str
    frequency: str
    interval_count: int
    starts_on: datetime.date
    ends_on: datetime.date | None
    account_id: uuid.UUID
    account_name: str
    category_id: uuid.UUID
    category_name: str
    amount: Money
    description: str
    payment_method: str | None
    is_active: bool
    last_error: str | None
    last_error_at: datetime.datetime | None
    next_due_on: datetime.date | None
    generated_late: int


class MonthFigures(BaseModel):
    income: Money
    expense: Money
    savings: Money


class OverviewOut(BaseModel):
    month: str
    currency: str
    balance: Money
    available_credit: Money
    current: MonthFigures
    previous: MonthFigures
    unbudgeted_spend: Money
    budget_total: Money
    budget_spent: Money


class MonthPoint(BaseModel):
    month: str
    income: Money
    expense: Money
    savings: Money


class MonthlyOut(BaseModel):
    year: int
    months: list[MonthPoint]


class CategoryTotalOut(BaseModel):
    category_id: uuid.UUID
    name: str
    kind: str
    color: str | None
    total: Money
    share: float


class CategoryTotalsOut(BaseModel):
    from_date: datetime.date
    to_date: datetime.date
    kind: str
    total: Money
    items: list[CategoryTotalOut]


class SavingsPoint(BaseModel):
    month: str
    savings: Money
    cumulative: Money
