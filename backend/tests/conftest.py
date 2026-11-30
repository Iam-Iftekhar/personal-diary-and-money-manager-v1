"""Test configuration.

The environment is set before any application module is imported, because the
engine is built from settings at import time.
"""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator
from typing import Any

# Must happen before importing app.*
os.environ["APP_ENV"] = "test"
os.environ["SECRET_KEY"] = "test-only-secret-key-0123456789abcdef0123456789"
os.environ["DATABASE_URL"] = os.environ.get(
    "IFTY_TEST_DATABASE_URL",
    "postgresql+psycopg://ifty:ifty_dev_password@127.0.0.1:5433/ifty_test",
)

import httpx  # noqa: E402
import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from alembic import command  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from support import TEST_DATABASE_URL, alembic_config, ensure_database  # noqa: E402


@pytest.fixture(scope="session")
def migrated_database() -> None:
    """Create the test database if needed, then bring it to head."""
    database = make_url(TEST_DATABASE_URL).database
    assert database is not None
    ensure_database(database)
    command.upgrade(alembic_config(), "head")


@pytest_asyncio.fixture
async def engine(migrated_database: None) -> AsyncIterator[AsyncEngine]:
    eng = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    try:
        yield eng
    finally:
        await eng.dispose()


@pytest_asyncio.fixture
async def seed(engine: AsyncEngine) -> AsyncIterator[dict[str, str]]:
    """Two tenants with the minimum rows needed to probe the constraints."""
    ids: dict[str, str] = {}

    async def insert_one(conn: Any, sql: str, params: dict[str, Any]) -> str:
        result = await conn.execute(text(sql), params)
        return str(result.scalar_one())

    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE users, audit_events CASCADE"))

        ids["user_a"] = await insert_one(
            conn,
            "INSERT INTO users (email, password_hash, display_name) "
            "VALUES (:email, :pw, 'Ada') RETURNING id",
            {"email": "ada@example.test", "pw": "$argon2id$test"},
        )
        ids["user_b"] = await insert_one(
            conn,
            "INSERT INTO users (email, password_hash, display_name) "
            "VALUES (:email, :pw, 'Grace') RETURNING id",
            {"email": "grace@example.test", "pw": "$argon2id$test"},
        )
        ids["account_a"] = await insert_one(
            conn,
            "INSERT INTO accounts (user_id, name, kind) "
            "VALUES (:user, 'Cash', 'cash') RETURNING id",
            {"user": ids["user_a"]},
        )
        ids["account_b"] = await insert_one(
            conn,
            "INSERT INTO accounts (user_id, name, kind) "
            "VALUES (:user, 'Cash', 'cash') RETURNING id",
            {"user": ids["user_b"]},
        )
        ids["category_a_expense"] = await insert_one(
            conn,
            "INSERT INTO categories (user_id, name, kind) "
            "VALUES (:user, 'Groceries', 'expense') RETURNING id",
            {"user": ids["user_a"]},
        )
        ids["category_a_income"] = await insert_one(
            conn,
            "INSERT INTO categories (user_id, name, kind) "
            "VALUES (:user, 'Salary', 'income') RETURNING id",
            {"user": ids["user_a"]},
        )
        ids["category_b_expense"] = await insert_one(
            conn,
            "INSERT INTO categories (user_id, name, kind) "
            "VALUES (:user, 'Groceries', 'expense') RETURNING id",
            {"user": ids["user_b"]},
        )
        ids["tag_a"] = await insert_one(
            conn,
            "INSERT INTO tags (user_id, name) VALUES (:user, 'morning') RETURNING id",
            {"user": ids["user_a"]},
        )
        ids["tag_b"] = await insert_one(
            conn,
            "INSERT INTO tags (user_id, name) VALUES (:user, 'evening') RETURNING id",
            {"user": ids["user_b"]},
        )
        ids["entry_a"] = await insert_one(
            conn,
            "INSERT INTO diary_entries (user_id, title, entry_date, document, content_text) "
            "VALUES (:user, 'A slow morning', '2026-11-01', CAST(:document AS jsonb), "
            "'Rained all night.') RETURNING id",
            {
                "user": ids["user_a"],
                "document": json.dumps({"type": "doc", "schemaVersion": 1, "content": []}),
            },
        )
        ids["media_a"] = await insert_one(
            conn,
            "INSERT INTO media_assets (user_id, storage_key, mime, byte_size, width, height, "
            "sha256) VALUES (:user, 'a/one.webp', 'image/webp', 1024, 800, 600, :sha) "
            "RETURNING id",
            {"user": ids["user_a"], "sha": "a" * 64},
        )
        ids["rule_a"] = await insert_one(
            conn,
            "INSERT INTO recurring_rules (user_id, kind, frequency, starts_on, account_id, "
            "category_id, amount, description) VALUES (:user, 'expense', 'monthly', "
            "'2026-01-01', :account, :category, 500.00, 'Rent') RETURNING id",
            {
                "user": ids["user_a"],
                "account": ids["account_a"],
                "category": ids["category_a_expense"],
            },
        )
        ids["transaction_a"] = await insert_one(
            conn,
            "INSERT INTO transactions (user_id, account_id, category_id, kind, amount, "
            "occurred_on, description) VALUES (:user, :account, :category, 'expense', "
            "12.50, '2026-11-02', 'Vegetables') RETURNING id",
            {
                "user": ids["user_a"],
                "account": ids["account_a"],
                "category": ids["category_a_expense"],
            },
        )

    yield ids

    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE users, audit_events CASCADE"))


@pytest.fixture(autouse=True)
def reset_failure_counters() -> Any:
    from app.services.rate_limit import limiter

    limiter.reset()
    yield
    limiter.reset()


@pytest_asyncio.fixture
async def clean_db(engine: AsyncEngine) -> AsyncIterator[None]:
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE users, audit_events CASCADE"))
    yield


@pytest_asyncio.fixture
async def client(clean_db: None) -> AsyncIterator[httpx.AsyncClient]:
    """An HTTP client with a cookie jar, pointed at a fresh application."""
    from app.main import create_app

    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as http:
        await http.get("/api/v1/auth/csrf")
        yield http
