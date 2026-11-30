"""Helpers shared by the test suite: throwaway databases and Alembic config."""

from __future__ import annotations

import os
from pathlib import Path

import psycopg
from alembic.config import Config
from sqlalchemy.engine import URL, make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]

# Tests never point at the development database unless explicitly told to.
TEST_DATABASE_URL = os.environ.get(
    "IFTY_TEST_DATABASE_URL",
    "postgresql+psycopg://ifty:ifty_dev_password@127.0.0.1:5433/ifty_test",
)


def dsn(url: URL, database: str) -> str:
    """Plain psycopg DSN for the same server, on another database."""
    return (
        f"postgresql://{url.username}:{url.password}"
        f"@{url.host}:{url.port or 5432}/{database}"
    )


def ensure_database(database: str, url_string: str = TEST_DATABASE_URL) -> None:
    url = make_url(url_string)
    with psycopg.connect(dsn(url, "postgres"), autocommit=True) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (database,)
        ).fetchone()
        if exists is None:
            conn.execute(f'CREATE DATABASE "{database}"')


def alembic_config(database_url: str | None = None) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    if database_url is not None:
        config.set_main_option("sqlalchemy.url", database_url)
    return config


def table_names(url_string: str) -> set[str]:
    url = make_url(url_string)
    with psycopg.connect(dsn(url, url.database or "postgres")) as conn:
        rows = conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        ).fetchall()
    return {row[0] for row in rows}
