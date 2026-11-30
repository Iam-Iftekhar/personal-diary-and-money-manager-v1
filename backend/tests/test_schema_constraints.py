"""Constraint tests: the database must refuse what the service layer should never send.

Every case is a raw SQL insert or delete, bypassing the application entirely.
Each asserts the PostgreSQL SQLSTATE that fired, so a test cannot pass because
of an unrelated error.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

FK_VIOLATION = "23503"
CHECK_VIOLATION = "23514"
UNIQUE_VIOLATION = "23505"


def assert_sqlstate(exc_info: pytest.ExceptionInfo[IntegrityError], expected: str) -> None:
    orig: Any = exc_info.value.orig
    actual = getattr(orig, "sqlstate", None)
    assert actual == expected, f"expected SQLSTATE {expected}, got {actual}: {orig!r}"


async def test_valid_transaction_is_accepted(engine: Any, seed: dict[str, str]) -> None:
    """Positive control: the same shape of insert succeeds when ownership matches."""
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO transactions (user_id, account_id, category_id, kind, amount, "
                "occurred_on, description) VALUES (:user, :account, :category, 'expense', "
                "10.00, '2026-11-03', 'Lunch')"
            ),
            {
                "user": seed["user_a"],
                "account": seed["account_a"],
                "category": seed["category_a_expense"],
            },
        )
        total = (
            await conn.execute(
                text("SELECT count(*) FROM transactions WHERE user_id = :user"),
                {"user": seed["user_a"]},
            )
        ).scalar_one()
    assert total == 2


async def test_transaction_cannot_use_another_tenants_account(
    engine: Any, seed: dict[str, str]
) -> None:
    with pytest.raises(IntegrityError) as exc_info:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO transactions (user_id, account_id, category_id, kind, amount, "
                    "occurred_on, description) VALUES (:user, :foreign_account, :category, "
                    "'expense', 10.00, '2026-11-03', 'Cross-tenant')"
                ),
                {
                    "user": seed["user_b"],
                    "foreign_account": seed["account_a"],
                    "category": seed["category_b_expense"],
                },
            )
    assert_sqlstate(exc_info, FK_VIOLATION)


async def test_entry_cannot_be_tagged_with_another_tenants_tag(
    engine: Any, seed: dict[str, str]
) -> None:
    with pytest.raises(IntegrityError) as exc_info:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO diary_entry_tags (entry_id, tag_id, user_id) "
                    "VALUES (:entry, :tag, :user)"
                ),
                {
                    "entry": seed["entry_a"],
                    "tag": seed["tag_b"],
                    "user": seed["user_a"],
                },
            )
    assert_sqlstate(exc_info, FK_VIOLATION)


async def test_entry_cannot_reference_another_tenants_media(
    engine: Any, seed: dict[str, str]
) -> None:
    with pytest.raises(IntegrityError) as exc_info:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO diary_entry_media (entry_id, asset_id, user_id) "
                    "VALUES (:entry, :asset, :user)"
                ),
                {
                    "entry": seed["entry_a"],
                    "asset": seed["media_a"],
                    "user": seed["user_b"],
                },
            )
    assert_sqlstate(exc_info, FK_VIOLATION)


async def test_transaction_kind_must_match_category_kind(
    engine: Any, seed: dict[str, str]
) -> None:
    with pytest.raises(IntegrityError) as exc_info:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO transactions (user_id, account_id, category_id, kind, amount, "
                    "occurred_on, description) VALUES (:user, :account, :income_category, "
                    "'expense', 10.00, '2026-11-03', 'Mislabelled')"
                ),
                {
                    "user": seed["user_a"],
                    "account": seed["account_a"],
                    "income_category": seed["category_a_income"],
                },
            )
    assert_sqlstate(exc_info, FK_VIOLATION)


async def test_budget_cannot_target_an_income_category(
    engine: Any, seed: dict[str, str]
) -> None:
    with pytest.raises(IntegrityError) as exc_info:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO budgets (user_id, period_month, category_id, amount_limit) "
                    "VALUES (:user, '2026-11-01', :category, 5000.00)"
                ),
                {"user": seed["user_a"], "category": seed["category_a_income"]},
            )
    assert_sqlstate(exc_info, FK_VIOLATION)


async def test_negative_amount_is_rejected(engine: Any, seed: dict[str, str]) -> None:
    with pytest.raises(IntegrityError) as exc_info:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO transactions (user_id, account_id, category_id, kind, amount, "
                    "occurred_on, description) VALUES (:user, :account, :category, 'expense', "
                    "-1.00, '2026-11-03', 'Negative')"
                ),
                {
                    "user": seed["user_a"],
                    "account": seed["account_a"],
                    "category": seed["category_a_expense"],
                },
            )
    assert_sqlstate(exc_info, CHECK_VIOLATION)


async def test_v1_refuses_a_second_currency(engine: Any, seed: dict[str, str]) -> None:
    with pytest.raises(IntegrityError) as exc_info:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO accounts (user_id, name, kind, currency) "
                    "VALUES (:user, 'Dollars', 'bank', 'USD')"
                ),
                {"user": seed["user_a"]},
            )
    assert_sqlstate(exc_info, CHECK_VIOLATION)


async def test_admin_without_a_second_factor_is_rejected(
    engine: Any, seed: dict[str, str]
) -> None:
    with pytest.raises(IntegrityError) as exc_info:
        async with engine.begin() as conn:
            await conn.execute(
                text("UPDATE users SET role = 'admin' WHERE id = :user"),
                {"user": seed["user_a"]},
            )
    assert_sqlstate(exc_info, CHECK_VIOLATION)


async def test_transfer_between_one_account_and_itself_is_rejected(
    engine: Any, seed: dict[str, str]
) -> None:
    with pytest.raises(IntegrityError) as exc_info:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO transfers (user_id, from_account_id, to_account_id, amount, "
                    "occurred_on) VALUES (:user, :account, :account, 10.00, '2026-11-03')"
                ),
                {"user": seed["user_a"], "account": seed["account_a"]},
            )
    assert_sqlstate(exc_info, CHECK_VIOLATION)


async def test_the_same_occurrence_cannot_be_generated_twice(
    engine: Any, seed: dict[str, str]
) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO recurring_occurrences (rule_id, user_id, occurrence_on) "
                "VALUES (:rule, :user, '2026-11-01')"
            ),
            {"rule": seed["rule_a"], "user": seed["user_a"]},
        )

    with pytest.raises(IntegrityError) as exc_info:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO recurring_occurrences (rule_id, user_id, occurrence_on) "
                    "VALUES (:rule, :user, '2026-11-01')"
                ),
                {"rule": seed["rule_a"], "user": seed["user_a"]},
            )
    assert_sqlstate(exc_info, UNIQUE_VIOLATION)


async def test_one_transaction_cannot_back_two_occurrences(
    engine: Any, seed: dict[str, str]
) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO recurring_occurrences (rule_id, user_id, occurrence_on, "
                "transaction_id) VALUES (:rule, :user, '2026-09-01', :txn)"
            ),
            {
                "rule": seed["rule_a"],
                "user": seed["user_a"],
                "txn": seed["transaction_a"],
            },
        )

    with pytest.raises(IntegrityError) as exc_info:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO recurring_occurrences (rule_id, user_id, occurrence_on, "
                    "transaction_id) VALUES (:rule, :user, '2026-10-01', :txn)"
                ),
                {
                    "rule": seed["rule_a"],
                    "user": seed["user_a"],
                    "txn": seed["transaction_a"],
                },
            )
    assert_sqlstate(exc_info, UNIQUE_VIOLATION)


async def test_media_referenced_by_an_entry_cannot_be_deleted(
    engine: Any, seed: dict[str, str]
) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO diary_entry_media (entry_id, asset_id, user_id) "
                "VALUES (:entry, :asset, :user)"
            ),
            {
                "entry": seed["entry_a"],
                "asset": seed["media_a"],
                "user": seed["user_a"],
            },
        )

    with pytest.raises(IntegrityError) as exc_info:
        async with engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM media_assets WHERE id = :asset"),
                {"asset": seed["media_a"]},
            )
    assert_sqlstate(exc_info, FK_VIOLATION)


async def test_deleting_an_account_with_history_is_refused(
    engine: Any, seed: dict[str, str]
) -> None:
    with pytest.raises(IntegrityError) as exc_info:
        async with engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM accounts WHERE id = :account"),
                {"account": seed["account_a"]},
            )
    assert_sqlstate(exc_info, FK_VIOLATION)
