"""Money: accounts, categories, the ledger, transfers, budgets, bills, rules.

Rules that the routes enforce on top of the database:

* every id is looked up with the caller's ``user_id`` in the same query, so a
  foreign id is a 404 and never a 403 (nothing about another tenant leaks);
* a transaction's kind must match its category's kind, and its currency comes
  from its account — the client cannot choose either;
* a transfer is one row between two of the caller's accounts in one currency,
  which is why it can never enter income or expense;
* a bill payment writes the expense and the paid marker in one commit;
* a rule that already generated a transaction refuses deletion, so archiving is
  the path that keeps history intact.
"""

from __future__ import annotations

import base64
import binascii
import csv
import datetime
import io
import uuid
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import and_, func, select, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import ReadyAuth, SessionDep, verify_csrf
from app.models import (
    Account,
    Bill,
    Budget,
    Category,
    RecurringOccurrence,
    RecurringRule,
    Transaction,
    Transfer,
)
from app.schemas.finance import (
    AccountIn,
    AccountOut,
    AccountPatchIn,
    BillIn,
    BillOut,
    BillPayIn,
    BudgetIn,
    BudgetOut,
    CategoryIn,
    CategoryOut,
    CategoryPatchIn,
    OverviewOut,
    RecurringIn,
    RecurringOut,
    RecurringPatchIn,
    TransactionIn,
    TransactionListOut,
    TransactionOut,
    TransferIn,
    TransferOut,
)
from app.services import audit
from app.services.finance import (
    CurrencyMix,
    account_balances,
    bill_out,
    budget_progress,
    upcoming_bills,
)
from app.services.finance import overview as month_overview
from app.services.money import MonthError, parse_month, quantize, today_for
from app.services.recurrence import next_due

router = APIRouter(prefix="/api/v1/finance", tags=["finance"])

DEFAULT_LIMIT = 20
MAX_LIMIT = 100
EXPORT_LIMIT = 20_000


def _month(value: str | None, auth: ReadyAuth) -> datetime.date:
    try:
        return parse_month(value, today=today_for(auth.user.timezone))
    except MonthError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="invalid_month"
        ) from error


def _today(auth: ReadyAuth) -> datetime.date:
    return today_for(auth.user.timezone)


def _conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


def _unprocessable(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)


async def _load_account(
    db: AsyncSession, user: Any, account_id: uuid.UUID
) -> Account:
    account = await db.scalar(
        select(Account).where(Account.id == account_id, Account.user_id == user.id)
    )
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="account_not_found"
        )
    return account


async def _load_category(
    db: AsyncSession, user: Any, category_id: uuid.UUID
) -> Category:
    category = await db.scalar(
        select(Category).where(Category.id == category_id, Category.user_id == user.id)
    )
    if category is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="category_not_found"
        )
    return category


async def _checked_references(
    db: AsyncSession, user: Any, *, account_id: uuid.UUID, category_id: uuid.UUID, kind: str
) -> tuple[Account, Category]:
    account = await _load_account(db, user, account_id)
    category = await _load_category(db, user, category_id)
    if category.kind != kind:
        raise _unprocessable("category_kind_mismatch")
    return account, category


def _txn_out(row: Transaction, account_name: str, category_name: str) -> TransactionOut:
    return TransactionOut(
        id=row.id,
        account_id=row.account_id,
        account_name=account_name,
        category_id=row.category_id,
        category_name=category_name,
        kind=row.kind,
        amount=quantize(row.amount),
        occurred_on=row.occurred_on,
        description=row.description,
        notes=row.notes,
        payment_method=row.payment_method,
        recurring_rule_id=row.recurring_rule_id,
        created_at=row.created_at,
    )


# --------------------------------------------------------------------- accounts


def _account_out(account: Account, balance: Decimal) -> AccountOut:
    available: Decimal | None = None
    if account.kind == "card" and account.credit_limit is not None:
        available = quantize(account.credit_limit + balance)
    return AccountOut(
        id=account.id,
        name=account.name,
        kind=account.kind,
        currency=account.currency,
        opening_balance=quantize(account.opening_balance),
        credit_limit=account.credit_limit,
        balance=balance,
        available_credit=available,
        is_archived=account.is_archived,
        created_at=account.created_at,
    )


@router.get("/accounts", response_model=list[AccountOut])
async def list_accounts(auth: ReadyAuth, db: SessionDep) -> list[AccountOut]:
    rows = list(
        await db.scalars(
            select(Account)
            .where(Account.user_id == auth.user.id)
            .order_by(Account.is_archived, Account.created_at)
        )
    )
    balances = await account_balances(db, auth.user.id)
    return [_account_out(row, balances.get(row.id, Decimal("0.00"))) for row in rows]


@router.post(
    "/accounts",
    status_code=status.HTTP_201_CREATED,
    response_model=AccountOut,
    dependencies=[Depends(verify_csrf)],
)
async def create_account(
    payload: AccountIn, request: Request, auth: ReadyAuth, db: SessionDep
) -> AccountOut:
    account = Account(
        user_id=auth.user.id,
        name=payload.name,
        kind=payload.kind,
        currency=auth.user.currency,
        opening_balance=quantize(payload.opening_balance),
        credit_limit=payload.credit_limit,
        is_archived=payload.is_archived,
    )
    db.add(account)
    try:
        await db.flush()
    except IntegrityError as error:
        await db.rollback()
        raise _conflict("account_exists") from error
    await audit.record(
        db,
        "finance.account.created",
        actor=auth.user,
        target_type="account",
        target_id=account.id,
        request=request,
        metadata={"kind": account.kind},
    )
    await db.commit()
    return _account_out(account, quantize(account.opening_balance))


@router.patch(
    "/accounts/{account_id}",
    response_model=AccountOut,
    dependencies=[Depends(verify_csrf)],
)
async def update_account(
    account_id: uuid.UUID,
    payload: AccountPatchIn,
    request: Request,
    auth: ReadyAuth,
    db: SessionDep,
) -> AccountOut:
    account = await _load_account(db, auth.user, account_id)
    fields = payload.model_fields_set

    if "name" in fields and payload.name is not None:
        account.name = payload.name
    if "opening_balance" in fields and payload.opening_balance is not None:
        account.opening_balance = quantize(payload.opening_balance)
    if "is_archived" in fields and payload.is_archived is not None:
        account.is_archived = payload.is_archived
    if payload.clear_credit_limit:
        account.credit_limit = None
    elif "credit_limit" in fields and payload.credit_limit is not None:
        if account.kind != "card":
            raise _unprocessable("credit_limit_only_for_cards")
        account.credit_limit = payload.credit_limit

    try:
        await db.flush()
    except IntegrityError as error:
        await db.rollback()
        raise _conflict("account_exists") from error
    await audit.record(
        db,
        "finance.account.updated",
        actor=auth.user,
        target_type="account",
        target_id=account.id,
        request=request,
    )
    await db.commit()
    balances = await account_balances(db, auth.user.id)
    return _account_out(account, balances.get(account.id, Decimal("0.00")))


@router.delete(
    "/accounts/{account_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf)],
)
async def delete_account(
    account_id: uuid.UUID, request: Request, auth: ReadyAuth, db: SessionDep
) -> None:
    account = await _load_account(db, auth.user, account_id)
    await audit.record(
        db,
        "finance.account.deleted",
        actor=auth.user,
        target_type="account",
        target_id=account.id,
        request=request,
    )
    await db.delete(account)
    try:
        await db.commit()
    except IntegrityError as error:
        await db.rollback()
        raise _conflict("account_in_use") from error


# ------------------------------------------------------------------- categories


def _category_out(row: Category) -> CategoryOut:
    return CategoryOut(
        id=row.id,
        name=row.name,
        kind=row.kind,
        color=row.color,
        is_archived=row.is_archived,
    )


@router.get("/categories", response_model=list[CategoryOut])
async def list_categories(auth: ReadyAuth, db: SessionDep) -> list[CategoryOut]:
    rows = await db.scalars(
        select(Category)
        .where(Category.user_id == auth.user.id)
        .order_by(Category.kind, Category.name)
    )
    return [_category_out(row) for row in rows]


@router.post(
    "/categories",
    status_code=status.HTTP_201_CREATED,
    response_model=CategoryOut,
    dependencies=[Depends(verify_csrf)],
)
async def create_category(
    payload: CategoryIn, request: Request, auth: ReadyAuth, db: SessionDep
) -> CategoryOut:
    category = Category(
        user_id=auth.user.id,
        name=payload.name,
        kind=payload.kind,
        color=payload.color,
        is_archived=payload.is_archived,
    )
    db.add(category)
    try:
        await db.flush()
    except IntegrityError as error:
        await db.rollback()
        raise _conflict("category_exists") from error
    await audit.record(
        db,
        "finance.category.created",
        actor=auth.user,
        target_type="category",
        target_id=category.id,
        request=request,
    )
    await db.commit()
    return _category_out(category)


@router.patch(
    "/categories/{category_id}",
    response_model=CategoryOut,
    dependencies=[Depends(verify_csrf)],
)
async def update_category(
    category_id: uuid.UUID,
    payload: CategoryPatchIn,
    request: Request,
    auth: ReadyAuth,
    db: SessionDep,
) -> CategoryOut:
    category = await _load_category(db, auth.user, category_id)
    fields = payload.model_fields_set
    if "name" in fields and payload.name is not None:
        category.name = payload.name
    if "color" in fields:
        category.color = payload.color
    if "is_archived" in fields and payload.is_archived is not None:
        category.is_archived = payload.is_archived
    try:
        await db.flush()
    except IntegrityError as error:
        await db.rollback()
        raise _conflict("category_exists") from error
    await audit.record(
        db,
        "finance.category.updated",
        actor=auth.user,
        target_type="category",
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
    category = await _load_category(db, auth.user, category_id)
    await audit.record(
        db,
        "finance.category.deleted",
        actor=auth.user,
        target_type="category",
        target_id=category.id,
        request=request,
    )
    await db.delete(category)
    try:
        await db.commit()
    except IntegrityError as error:
        await db.rollback()
        raise _conflict("category_in_use") from error


# ----------------------------------------------------------------- transactions


def _transaction_filters(
    auth: ReadyAuth,
    *,
    kind: str | None,
    category_id: uuid.UUID | None,
    account_id: uuid.UUID | None,
    from_date: datetime.date | None,
    to_date: datetime.date | None,
    q: str | None,
) -> list[Any]:
    conditions: list[Any] = [Transaction.user_id == auth.user.id]
    if kind is not None:
        conditions.append(Transaction.kind == kind)
    if category_id is not None:
        conditions.append(Transaction.category_id == category_id)
    if account_id is not None:
        conditions.append(Transaction.account_id == account_id)
    if from_date is not None:
        conditions.append(Transaction.occurred_on >= from_date)
    if to_date is not None:
        conditions.append(Transaction.occurred_on <= to_date)
    if q:
        pattern = f"%{q}%"
        conditions.append(
            Transaction.description.ilike(pattern) | Transaction.notes.ilike(pattern)
        )
    return conditions


def _encode_cursor(row: Transaction) -> str:
    raw = f"{row.occurred_on.isoformat()}|{row.id}"
    return base64.urlsafe_b64encode(raw.encode("ascii")).decode("ascii")


def _decode_cursor(value: str) -> tuple[datetime.date, uuid.UUID]:
    try:
        padded = value + "=" * (-len(value) % 4)
        day, identifier = (
            base64.urlsafe_b64decode(padded.encode("ascii")).decode("ascii").split("|")
        )
        return datetime.date.fromisoformat(day), uuid.UUID(identifier)
    except (ValueError, UnicodeDecodeError, binascii.Error) as error:
        raise _unprocessable("invalid_cursor") from error


@router.get("/transactions", response_model=TransactionListOut)
async def list_transactions(
    auth: ReadyAuth,
    db: SessionDep,
    kind: Annotated[str | None, Query(pattern="^(income|expense)$")] = None,
    category: uuid.UUID | None = None,
    account: uuid.UUID | None = None,
    from_date: Annotated[datetime.date | None, Query(alias="from")] = None,
    to_date: Annotated[datetime.date | None, Query(alias="to")] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    cursor: str | None = None,
) -> TransactionListOut:
    conditions = _transaction_filters(
        auth,
        kind=kind,
        category_id=category,
        account_id=account,
        from_date=from_date,
        to_date=to_date,
        q=q,
    )
    if cursor:
        day, identifier = _decode_cursor(cursor)
        conditions.append(tuple_(Transaction.occurred_on, Transaction.id) < tuple_(day, identifier))

    rows = (
        await db.execute(
            select(Transaction, Account.name, Category.name)
            .join(
                Account,
                and_(Account.id == Transaction.account_id, Account.user_id == Transaction.user_id),
            )
            .join(
                Category,
                and_(
                    Category.id == Transaction.category_id,
                    Category.user_id == Transaction.user_id,
                ),
            )
            .where(*conditions)
            .order_by(Transaction.occurred_on.desc(), Transaction.id.desc())
            .limit(limit + 1)
        )
    ).all()
    has_more = len(rows) > limit
    page = rows[:limit]
    return TransactionListOut(
        items=[_txn_out(row[0], row[1], row[2]) for row in page],
        next_cursor=_encode_cursor(page[-1][0]) if has_more and page else None,
    )


@router.get("/transactions/export.csv")
async def export_transactions(
    auth: ReadyAuth,
    db: SessionDep,
    kind: Annotated[str | None, Query(pattern="^(income|expense)$")] = None,
    category: uuid.UUID | None = None,
    account: uuid.UUID | None = None,
    from_date: Annotated[datetime.date | None, Query(alias="from")] = None,
    to_date: Annotated[datetime.date | None, Query(alias="to")] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
) -> Response:
    conditions = _transaction_filters(
        auth,
        kind=kind,
        category_id=category,
        account_id=account,
        from_date=from_date,
        to_date=to_date,
        q=q,
    )
    rows = (
        await db.execute(
            select(Transaction, Account.name, Category.name)
            .join(
                Account,
                and_(Account.id == Transaction.account_id, Account.user_id == Transaction.user_id),
            )
            .join(
                Category,
                and_(
                    Category.id == Transaction.category_id,
                    Category.user_id == Transaction.user_id,
                ),
            )
            .where(*conditions)
            .order_by(Transaction.occurred_on, Transaction.id)
            .limit(EXPORT_LIMIT)
        )
    ).all()

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        ["date", "kind", "description", "category", "account", "amount", "method", "notes"]
    )
    for transaction, account_name, category_name in rows:
        writer.writerow(
            [
                transaction.occurred_on.isoformat(),
                transaction.kind,
                transaction.description,
                category_name,
                account_name,
                f"{transaction.amount:.2f}",
                transaction.payment_method or "",
                transaction.notes or "",
            ]
        )
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="ifty-transactions.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.post(
    "/transactions",
    status_code=status.HTTP_201_CREATED,
    response_model=TransactionOut,
    dependencies=[Depends(verify_csrf)],
)
async def create_transaction(
    payload: TransactionIn, request: Request, auth: ReadyAuth, db: SessionDep
) -> TransactionOut:
    account, category = await _checked_references(
        db,
        auth.user,
        account_id=payload.account_id,
        category_id=payload.category_id,
        kind=payload.kind,
    )
    if account.is_archived or category.is_archived:
        raise _unprocessable("archived_reference")
    transaction = Transaction(
        user_id=auth.user.id,
        account_id=account.id,
        category_id=category.id,
        kind=payload.kind,
        currency=account.currency,
        amount=quantize(payload.amount),
        occurred_on=payload.occurred_on,
        description=payload.description,
        notes=payload.notes,
        payment_method=payload.payment_method,
    )
    db.add(transaction)
    await db.flush()
    await audit.record(
        db,
        "finance.transaction.created",
        actor=auth.user,
        target_type="transaction",
        target_id=transaction.id,
        request=request,
        metadata={"kind": transaction.kind, "month": transaction.occurred_on.strftime("%Y-%m")},
    )
    await db.commit()
    return _txn_out(transaction, account.name, category.name)


@router.delete(
    "/transactions/{transaction_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf)],
)
async def delete_transaction(
    transaction_id: uuid.UUID, request: Request, auth: ReadyAuth, db: SessionDep
) -> None:
    transaction = await db.scalar(
        select(Transaction).where(
            Transaction.id == transaction_id, Transaction.user_id == auth.user.id
        )
    )
    if transaction is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="transaction_not_found"
        )
    generated = await db.scalar(
        select(RecurringOccurrence.id).where(
            RecurringOccurrence.transaction_id == transaction.id
        )
    )
    if generated is not None:
        raise _conflict("transaction_from_schedule")
    await audit.record(
        db,
        "finance.transaction.deleted",
        actor=auth.user,
        target_type="transaction",
        target_id=transaction.id,
        request=request,
    )
    await db.delete(transaction)
    await db.commit()


# -------------------------------------------------------------------- transfers


@router.get("/transfers", response_model=list[TransferOut])
async def list_transfers(
    auth: ReadyAuth, db: SessionDep, limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50
) -> list[TransferOut]:
    source = Account.__table__.alias("source")
    target = Account.__table__.alias("target")
    rows = (
        await db.execute(
            select(Transfer, source.c.name, target.c.name)
            .join(
                source,
                and_(source.c.id == Transfer.from_account_id, source.c.user_id == Transfer.user_id),
            )
            .join(
                target,
                and_(target.c.id == Transfer.to_account_id, target.c.user_id == Transfer.user_id),
            )
            .where(Transfer.user_id == auth.user.id)
            .order_by(Transfer.occurred_on.desc(), Transfer.created_at.desc())
            .limit(limit)
        )
    ).all()
    return [
        TransferOut(
            id=row[0].id,
            from_account_id=row[0].from_account_id,
            from_account_name=row[1],
            to_account_id=row[0].to_account_id,
            to_account_name=row[2],
            amount=quantize(row[0].amount),
            occurred_on=row[0].occurred_on,
            note=row[0].note,
            created_at=row[0].created_at,
        )
        for row in rows
    ]


@router.post(
    "/transfers",
    status_code=status.HTTP_201_CREATED,
    response_model=TransferOut,
    dependencies=[Depends(verify_csrf)],
)
async def create_transfer(
    payload: TransferIn, request: Request, auth: ReadyAuth, db: SessionDep
) -> TransferOut:
    source = await _load_account(db, auth.user, payload.from_account_id)
    target = await _load_account(db, auth.user, payload.to_account_id)
    if source.currency != target.currency:
        raise _unprocessable("cross_currency_transfer")
    if source.is_archived or target.is_archived:
        raise _unprocessable("archived_reference")
    transfer = Transfer(
        user_id=auth.user.id,
        from_account_id=source.id,
        to_account_id=target.id,
        currency=source.currency,
        amount=quantize(payload.amount),
        occurred_on=payload.occurred_on,
        note=payload.note,
    )
    db.add(transfer)
    await db.flush()
    await audit.record(
        db,
        "finance.transfer.created",
        actor=auth.user,
        target_type="transfer",
        target_id=transfer.id,
        request=request,
    )
    await db.commit()
    return TransferOut(
        id=transfer.id,
        from_account_id=transfer.from_account_id,
        from_account_name=source.name,
        to_account_id=transfer.to_account_id,
        to_account_name=target.name,
        amount=quantize(transfer.amount),
        occurred_on=transfer.occurred_on,
        note=transfer.note,
        created_at=transfer.created_at,
    )


@router.delete(
    "/transfers/{transfer_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf)],
)
async def delete_transfer(
    transfer_id: uuid.UUID, request: Request, auth: ReadyAuth, db: SessionDep
) -> None:
    transfer = await db.scalar(
        select(Transfer).where(
            Transfer.id == transfer_id, Transfer.user_id == auth.user.id
        )
    )
    if transfer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="transfer_not_found"
        )
    await audit.record(
        db,
        "finance.transfer.deleted",
        actor=auth.user,
        target_type="transfer",
        target_id=transfer.id,
        request=request,
    )
    await db.delete(transfer)
    await db.commit()


# ---------------------------------------------------------------------- budgets


@router.get("/budgets", response_model=list[BudgetOut])
async def list_budgets(
    auth: ReadyAuth, db: SessionDep, month: str | None = None
) -> list[BudgetOut]:
    return await budget_progress(db, auth.user.id, _month(month, auth))


async def _budget_out(db: AsyncSession, user_id: uuid.UUID, budget: Budget) -> BudgetOut:
    for row in await budget_progress(db, user_id, budget.period_month):
        if row.id == budget.id:
            return row
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="budget_not_found")


@router.post(
    "/budgets",
    status_code=status.HTTP_201_CREATED,
    response_model=BudgetOut,
    dependencies=[Depends(verify_csrf)],
)
async def create_budget(
    payload: BudgetIn, request: Request, auth: ReadyAuth, db: SessionDep
) -> BudgetOut:
    if payload.category_id is not None:
        category = await _load_category(db, auth.user, payload.category_id)
        if category.kind != "expense":
            raise _unprocessable("budget_requires_expense_category")
    budget = Budget(
        user_id=auth.user.id,
        period_month=payload.period_month,
        category_id=payload.category_id,
        kind="expense",
        amount_limit=quantize(payload.amount_limit),
    )
    db.add(budget)
    try:
        await db.flush()
    except IntegrityError as error:
        await db.rollback()
        raise _conflict("budget_exists") from error
    await audit.record(
        db,
        "finance.budget.created",
        actor=auth.user,
        target_type="budget",
        target_id=budget.id,
        request=request,
    )
    await db.commit()
    return await _budget_out(db, auth.user.id, budget)


@router.delete(
    "/budgets/{budget_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf)],
)
async def delete_budget(
    budget_id: uuid.UUID, request: Request, auth: ReadyAuth, db: SessionDep
) -> None:
    budget = await db.scalar(
        select(Budget).where(Budget.id == budget_id, Budget.user_id == auth.user.id)
    )
    if budget is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="budget_not_found")
    await audit.record(
        db,
        "finance.budget.deleted",
        actor=auth.user,
        target_type="budget",
        target_id=budget.id,
        request=request,
    )
    await db.delete(budget)
    await db.commit()


# ------------------------------------------------------------------------ bills


@router.get("/bills", response_model=list[BillOut])
async def list_bills(
    auth: ReadyAuth,
    db: SessionDep,
    upcoming_days: Annotated[int, Query(ge=1, le=365)] = 30,
    include_paid: bool = False,
) -> list[BillOut]:
    return await upcoming_bills(
        db,
        auth.user.id,
        _today(auth),
        days=upcoming_days,
        include_paid=include_paid,
    )


@router.post(
    "/bills",
    status_code=status.HTTP_201_CREATED,
    response_model=BillOut,
    dependencies=[Depends(verify_csrf)],
)
async def create_bill(
    payload: BillIn, request: Request, auth: ReadyAuth, db: SessionDep
) -> BillOut:
    category_name = None
    if payload.category_id is not None:
        category = await _load_category(db, auth.user, payload.category_id)
        if category.kind != "expense":
            raise _unprocessable("bill_requires_expense_category")
        category_name = category.name
    bill = Bill(
        user_id=auth.user.id,
        name=payload.name,
        amount=quantize(payload.amount),
        due_on=payload.due_on,
        category_id=payload.category_id,
        notes=payload.notes,
    )
    db.add(bill)
    await db.flush()
    await audit.record(
        db,
        "finance.bill.created",
        actor=auth.user,
        target_type="bill",
        target_id=bill.id,
        request=request,
    )
    await db.commit()
    return bill_out(bill, category_name, _today(auth))


@router.post(
    "/bills/{bill_id}/pay",
    response_model=BillOut,
    dependencies=[Depends(verify_csrf)],
)
async def pay_bill(
    bill_id: uuid.UUID,
    payload: BillPayIn,
    request: Request,
    auth: ReadyAuth,
    db: SessionDep,
) -> BillOut:
    bill = await db.scalar(
        select(Bill).where(Bill.id == bill_id, Bill.user_id == auth.user.id)
    )
    if bill is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="bill_not_found")
    if bill.is_paid:
        raise _conflict("bill_already_paid")

    category_id = payload.category_id or bill.category_id
    if category_id is None:
        raise _unprocessable("bill_category_required")
    account, category = await _checked_references(
        db, auth.user, account_id=payload.account_id, category_id=category_id, kind="expense"
    )

    transaction = Transaction(
        user_id=auth.user.id,
        account_id=account.id,
        category_id=category.id,
        kind="expense",
        currency=account.currency,
        amount=quantize(bill.amount),
        occurred_on=payload.paid_on or _today(auth),
        description=bill.name,
        notes=f"Bill paid: {bill.name}",
    )
    db.add(transaction)
    await db.flush()

    bill.is_paid = True
    bill.paid_transaction_id = transaction.id
    await audit.record(
        db,
        "finance.bill.paid",
        actor=auth.user,
        target_type="bill",
        target_id=bill.id,
        request=request,
        metadata={"transaction_id": str(transaction.id)},
    )
    await db.commit()
    return bill_out(bill, category.name, _today(auth))


@router.delete(
    "/bills/{bill_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf)],
)
async def delete_bill(
    bill_id: uuid.UUID, request: Request, auth: ReadyAuth, db: SessionDep
) -> None:
    bill = await db.scalar(
        select(Bill).where(Bill.id == bill_id, Bill.user_id == auth.user.id)
    )
    if bill is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="bill_not_found")
    await audit.record(
        db,
        "finance.bill.deleted",
        actor=auth.user,
        target_type="bill",
        target_id=bill.id,
        request=request,
    )
    await db.delete(bill)
    try:
        await db.commit()
    except IntegrityError as error:
        await db.rollback()
        raise _conflict("bill_in_use") from error


# -------------------------------------------------------------------- recurring


@router.get("/recurring", response_model=list[RecurringOut])
async def list_recurring(auth: ReadyAuth, db: SessionDep) -> list[RecurringOut]:
    today = _today(auth)
    rows = (
        await db.execute(
            select(RecurringRule, Account.name, Category.name)
            .join(
                Account,
                and_(
                    Account.id == RecurringRule.account_id,
                    Account.user_id == RecurringRule.user_id,
                ),
            )
            .join(
                Category,
                and_(
                    Category.id == RecurringRule.category_id,
                    Category.user_id == RecurringRule.user_id,
                ),
            )
            .where(
                RecurringRule.user_id == auth.user.id,
                RecurringRule.archived_at.is_(None),
            )
            .order_by(RecurringRule.is_active.desc(), RecurringRule.starts_on.desc())
        )
    ).all()
    late = {
        row[0]: row[1]
        for row in (
            await db.execute(
                select(RecurringOccurrence.rule_id, func.count())
                .where(
                    RecurringOccurrence.user_id == auth.user.id,
                    RecurringOccurrence.generated_late.is_(True),
                )
                .group_by(RecurringOccurrence.rule_id)
            )
        ).all()
    }
    return [
        _recurring_out(rule, account_name, category_name, today, late.get(rule.id, 0))
        for rule, account_name, category_name in rows
    ]


@router.post(
    "/recurring",
    status_code=status.HTTP_201_CREATED,
    response_model=RecurringOut,
    dependencies=[Depends(verify_csrf)],
)
async def create_recurring(
    payload: RecurringIn, request: Request, auth: ReadyAuth, db: SessionDep
) -> RecurringOut:
    account, category = await _checked_references(
        db,
        auth.user,
        account_id=payload.account_id,
        category_id=payload.category_id,
        kind=payload.kind,
    )
    rule = RecurringRule(
        user_id=auth.user.id,
        kind=payload.kind,
        frequency=payload.frequency,
        interval_count=payload.interval_count,
        starts_on=payload.starts_on,
        ends_on=payload.ends_on,
        account_id=account.id,
        category_id=category.id,
        currency=account.currency,
        amount=quantize(payload.amount),
        description=payload.description,
        payment_method=payload.payment_method,
        is_active=payload.is_active,
    )
    db.add(rule)
    await db.flush()
    await audit.record(
        db,
        "finance.recurring.created",
        actor=auth.user,
        target_type="recurring_rule",
        target_id=rule.id,
        request=request,
        metadata={"frequency": rule.frequency},
    )
    await db.commit()
    return _recurring_out(rule, account.name, category.name, _today(auth), 0)


def _recurring_out(
    rule: RecurringRule,
    account_name: str,
    category_name: str,
    today: datetime.date,
    generated_late: int,
) -> RecurringOut:
    return RecurringOut(
        id=rule.id,
        kind=rule.kind,
        frequency=rule.frequency,
        interval_count=rule.interval_count,
        starts_on=rule.starts_on,
        ends_on=rule.ends_on,
        account_id=rule.account_id,
        account_name=account_name,
        category_id=rule.category_id,
        category_name=category_name,
        amount=quantize(rule.amount),
        description=rule.description,
        payment_method=rule.payment_method,
        is_active=rule.is_active,
        last_error=rule.last_error,
        last_error_at=rule.last_error_at,
        next_due_on=next_due(rule, after=today) if rule.is_active else None,
        generated_late=generated_late,
    )


@router.patch(
    "/recurring/{rule_id}",
    response_model=RecurringOut,
    dependencies=[Depends(verify_csrf)],
)
async def update_recurring(
    rule_id: uuid.UUID,
    payload: RecurringPatchIn,
    request: Request,
    auth: ReadyAuth,
    db: SessionDep,
) -> RecurringOut:
    rule = await db.scalar(
        select(RecurringRule).where(
            RecurringRule.id == rule_id, RecurringRule.user_id == auth.user.id
        )
    )
    if rule is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="rule_not_found"
        )
    fields = payload.model_fields_set
    if "amount" in fields and payload.amount is not None:
        rule.amount = quantize(payload.amount)
    if "description" in fields and payload.description is not None:
        rule.description = payload.description
    if "ends_on" in fields:
        rule.ends_on = payload.ends_on
    if "is_active" in fields and payload.is_active is not None:
        rule.is_active = payload.is_active
    if "account_id" in fields and payload.account_id is not None:
        account = await _load_account(db, auth.user, payload.account_id)
        rule.account_id = account.id
        rule.currency = account.currency
    if "category_id" in fields and payload.category_id is not None:
        category = await _load_category(db, auth.user, payload.category_id)
        if category.kind != rule.kind:
            raise _unprocessable("category_kind_mismatch")
        rule.category_id = category.id
    if rule.ends_on is not None and rule.ends_on < rule.starts_on:
        raise _unprocessable("ends_before_start")

    await db.flush()
    await audit.record(
        db,
        "finance.recurring.updated",
        actor=auth.user,
        target_type="recurring_rule",
        target_id=rule.id,
        request=request,
    )
    await db.commit()

    names = (
        await db.execute(
            select(Account.name, Category.name)
            .select_from(RecurringRule)
            .join(
                Account,
                and_(
                    Account.id == RecurringRule.account_id,
                    Account.user_id == RecurringRule.user_id,
                ),
            )
            .join(
                Category,
                and_(
                    Category.id == RecurringRule.category_id,
                    Category.user_id == RecurringRule.user_id,
                ),
            )
            .where(RecurringRule.id == rule.id)
        )
    ).one()
    late = await db.scalar(
        select(func.count())
        .select_from(RecurringOccurrence)
        .where(
            RecurringOccurrence.rule_id == rule.id,
            RecurringOccurrence.generated_late.is_(True),
        )
    )
    return _recurring_out(rule, names[0], names[1], _today(auth), late or 0)


@router.delete(
    "/recurring/{rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf)],
)
async def delete_recurring(
    rule_id: uuid.UUID, request: Request, auth: ReadyAuth, db: SessionDep
) -> None:
    rule = await db.scalar(
        select(RecurringRule).where(
            RecurringRule.id == rule_id, RecurringRule.user_id == auth.user.id
        )
    )
    if rule is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="rule_not_found"
        )
    generated = await db.scalar(
        select(func.count())
        .select_from(RecurringOccurrence)
        .where(RecurringOccurrence.rule_id == rule.id)
    )
    if generated:
        rule.is_active = False
        rule.archived_at = datetime.datetime.now(datetime.UTC)
        action = "finance.recurring.archived"
    else:
        await db.delete(rule)
        action = "finance.recurring.deleted"
    await audit.record(
        db,
        action,
        actor=auth.user,
        target_type="recurring_rule",
        target_id=rule.id,
        request=request,
    )
    await db.commit()


# --------------------------------------------------------------------- overview


@router.get("/overview", response_model=OverviewOut)
async def finance_overview(
    auth: ReadyAuth, db: SessionDep, month: str | None = None
) -> OverviewOut:
    start = _month(month, auth)
    try:
        return await month_overview(
            db, auth.user.id, start, currency=auth.user.currency
        )
    except CurrencyMix as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="currency_mix_detected",
        ) from error


__all__ = ["router"]
