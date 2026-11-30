"""Schema integrity: the shape of the database, checked by introspection.

These tests are the guard against silent regression: adding a table or a foreign
key that skips the tenant pattern fails here even if no service touches it yet.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

EXPECTED_TABLES = {
    "users",
    "sessions",
    "password_reset_tokens",
    "mfa_recovery_codes",
    "mfa_challenges",
    "audit_events",
    "tags",
    "diary_entries",
    "diary_entry_tags",
    "diary_entry_media",
    "diary_entry_versions",
    "media_assets",
    "accounts",
    "categories",
    "transactions",
    "transfers",
    "recurring_rules",
    "recurring_occurrences",
    "budgets",
    "bills",
    "task_categories",
    "tasks",
    "export_jobs",
}

TENANT_FK_QUERY = """
SELECT con.conname AS constraint_name,
       child.relname AS child_table,
       parent.relname AS parent_table,
       (
           SELECT array_agg(att.attname ORDER BY key.ord)
           FROM unnest(con.conkey) WITH ORDINALITY AS key(attnum, ord)
           JOIN pg_attribute att
             ON att.attrelid = con.conrelid AND att.attnum = key.attnum
       ) AS child_columns
FROM pg_constraint con
JOIN pg_class child ON child.oid = con.conrelid
JOIN pg_class parent ON parent.oid = con.confrelid
WHERE con.contype = 'f'
  AND EXISTS (
      SELECT 1 FROM pg_attribute a
      WHERE a.attrelid = con.conrelid AND a.attname = 'user_id'
  )
  AND EXISTS (
      SELECT 1 FROM pg_attribute a
      WHERE a.attrelid = con.confrelid AND a.attname = 'user_id'
  )
ORDER BY child.relname, con.conname
"""


async def test_all_twenty_three_tables_exist(engine: Any) -> None:
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            )
        ).scalars()
        tables = set(rows)

    assert tables == EXPECTED_TABLES | {"alembic_version"}, tables ^ EXPECTED_TABLES
    assert len(EXPECTED_TABLES) == 23


async def test_every_tenant_foreign_key_carries_user_id(engine: Any) -> None:
    async with engine.connect() as conn:
        rows = (await conn.execute(text(TENANT_FK_QUERY))).mappings().all()

    assert len(rows) >= 19, f"expected the tenant FK pattern to be present, found {len(rows)}"
    offenders = [
        f"{row['child_table']}.{row['constraint_name']} -> {row['parent_table']}: "
        f"{row['child_columns']}"
        for row in rows
        if "user_id" not in (row["child_columns"] or [])
    ]
    assert offenders == [], "tenant foreign keys missing user_id: " + "; ".join(offenders)


async def test_every_table_with_user_id_requires_it(engine: Any) -> None:
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    """
                    SELECT c.relname
                    FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'user_id'
                    WHERE c.relkind = 'r'
                      AND n.nspname = 'public'
                      AND NOT a.attnotnull
                    ORDER BY c.relname
                    """
                )
            )
        ).scalars()
        nullable = list(rows)

    assert nullable == [], f"user_id must be NOT NULL on: {nullable}"


async def test_full_text_column_is_generated_and_searchable(
    engine: Any, seed: dict[str, str]
) -> None:
    async with engine.connect() as conn:
        generated = (
            await conn.execute(
                text(
                    """
                    SELECT is_generated
                    FROM information_schema.columns
                    WHERE table_name = 'diary_entries' AND column_name = 'tsv'
                    """
                )
            )
        ).scalar_one()
        assert generated == "ALWAYS"

        found = (
            await conn.execute(
                text(
                    "SELECT id FROM diary_entries "
                    "WHERE user_id = :user AND tsv @@ websearch_to_tsquery('simple', :q)"
                ),
                {"user": seed["user_a"], "q": "rained"},
            )
        ).scalar_one()
    assert str(found) == seed["entry_a"]
