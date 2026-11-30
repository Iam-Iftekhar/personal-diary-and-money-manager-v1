"""Initial schema — all 23 tables, composite tenant keys, checks and indexes.

The baseline is written as explicit DDL rather than ``op.create_table`` calls so
that the tenant composite foreign keys, ``NULLS NOT DISTINCT`` uniqueness, the
partial indexes, the generated full-text column and the ``updated_at`` triggers
are exactly what PostgreSQL will run. The integrity tests in
``tests/test_schema_constraints.py`` and ``tests/test_schema_integrity.py``
execute against this migration, not against an ORM model.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


UPGRADE: tuple[str, ...] = (
    # ---------------------------------------------------------------- types
    "CREATE EXTENSION IF NOT EXISTS citext",
    "CREATE TYPE user_role AS ENUM ('user', 'admin')",
    "CREATE TYPE user_status AS ENUM ('active', 'suspended')",
    "CREATE TYPE mfa_state AS ENUM ('disabled', 'pending', 'enabled')",
    "CREATE TYPE diary_status AS ENUM ('draft', 'published')",
    "CREATE TYPE tx_kind AS ENUM ('income', 'expense')",
    "CREATE TYPE account_kind AS ENUM ('cash', 'bank', 'mobile_wallet', 'card')",
    "CREATE TYPE payment_method AS ENUM "
    "('cash', 'card', 'bank_transfer', 'mobile_wallet', 'other')",
    "CREATE TYPE recurrence_frequency AS ENUM ('daily', 'weekly', 'monthly', 'yearly')",
    "CREATE TYPE task_priority AS ENUM ('low', 'normal', 'high', 'urgent')",
    "CREATE TYPE task_status AS ENUM ('pending', 'completed')",
    "CREATE TYPE export_status AS ENUM ('queued', 'running', 'ready', 'failed', 'expired')",
    """
    CREATE FUNCTION set_updated_at() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        NEW.updated_at = now();
        RETURN NEW;
    END;
    $$
    """,
    # ------------------------------------------------------------- identity
    """
    CREATE TABLE users (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        email citext NOT NULL UNIQUE,
        password_hash text NOT NULL,
        display_name varchar(80) NOT NULL
            CHECK (length(btrim(display_name)) BETWEEN 1 AND 80),
        role user_role NOT NULL DEFAULT 'user',
        status user_status NOT NULL DEFAULT 'active',
        mfa_state mfa_state NOT NULL DEFAULT 'disabled',
        mfa_secret_enc bytea,
        mfa_confirmed_at timestamptz,
        last_totp_step bigint,
        timezone varchar(64) NOT NULL DEFAULT 'Asia/Dhaka',
        currency char(3) NOT NULL DEFAULT 'BDT' CHECK (currency = 'BDT'),
        week_starts_on smallint NOT NULL DEFAULT 0
            CHECK (week_starts_on BETWEEN 0 AND 6),
        last_login_at timestamptz,
        password_changed_at timestamptz NOT NULL DEFAULT now(),
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT users_admin_requires_mfa
            CHECK (role <> 'admin' OR mfa_state <> 'disabled')
    )
    """,
    "CREATE TRIGGER users_set_updated_at BEFORE UPDATE ON users "
    "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    """
    CREATE TABLE sessions (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        token_hash char(64) NOT NULL UNIQUE,
        user_agent varchar(255),
        ip_hash char(64),
        second_factor_at timestamptz,
        reauthenticated_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now(),
        last_used_at timestamptz,
        expires_at timestamptz NOT NULL,
        revoked_at timestamptz
    )
    """,
    "CREATE INDEX sessions_user_expires_idx ON sessions (user_id, expires_at)",
    "CREATE INDEX sessions_live_idx ON sessions (expires_at) WHERE revoked_at IS NULL",
    """
    CREATE TABLE password_reset_tokens (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        token_hash char(64) NOT NULL UNIQUE,
        expires_at timestamptz NOT NULL,
        used_at timestamptz,
        requested_ip_hash char(64),
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE mfa_recovery_codes (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        code_hash char(64) NOT NULL,
        used_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT mfa_recovery_codes_user_code_unique UNIQUE (user_id, code_hash)
    )
    """,
    """
    CREATE TABLE mfa_challenges (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        token_hash char(64) NOT NULL UNIQUE,
        expires_at timestamptz NOT NULL,
        attempts smallint NOT NULL DEFAULT 0 CHECK (attempts >= 0),
        consumed_at timestamptz,
        ip_hash char(64),
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX mfa_challenges_expires_idx ON mfa_challenges (expires_at)",
    """
    CREATE TABLE audit_events (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        actor_user_id uuid REFERENCES users(id) ON DELETE SET NULL,
        actor_role varchar(16),
        action varchar(64) NOT NULL,
        target_type varchar(32),
        target_id uuid,
        ip_hash char(64),
        user_agent varchar(255),
        metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
        created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX audit_events_created_idx ON audit_events (created_at DESC)",
    "CREATE INDEX audit_events_actor_idx ON audit_events (actor_user_id, created_at DESC)",
    "CREATE INDEX audit_events_action_idx ON audit_events (action, created_at DESC)",
    "CREATE INDEX audit_events_metadata_idx ON audit_events USING gin (metadata)",
    # ---------------------------------------------------------------- diary
    """
    CREATE TABLE tags (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name varchar(40) NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 40),
        color varchar(16),
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT tags_id_user_unique UNIQUE (id, user_id)
    )
    """,
    "CREATE UNIQUE INDEX tags_user_name_unique ON tags (user_id, lower(name))",
    "CREATE TRIGGER tags_set_updated_at BEFORE UPDATE ON tags "
    "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    """
    CREATE TABLE media_assets (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        purpose varchar(16) NOT NULL DEFAULT 'entry_image'
            CHECK (purpose IN ('entry_image', 'avatar')),
        storage_key varchar(255) NOT NULL UNIQUE,
        mime varchar(64) NOT NULL,
        byte_size integer NOT NULL CHECK (byte_size > 0),
        width integer NOT NULL CHECK (width > 0),
        height integer NOT NULL CHECK (height > 0),
        sha256 char(64) NOT NULL,
        original_name varchar(255),
        created_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT media_assets_id_user_unique UNIQUE (id, user_id)
    )
    """,
    "CREATE INDEX media_assets_user_created_idx ON media_assets (user_id, created_at)",
    "CREATE UNIQUE INDEX media_assets_one_avatar_per_user "
    "ON media_assets (user_id) WHERE purpose = 'avatar'",
    """
    CREATE TABLE diary_entries (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        title varchar(200) NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 200),
        entry_date date NOT NULL,
        document jsonb NOT NULL,
        content_text text NOT NULL DEFAULT '',
        status diary_status NOT NULL DEFAULT 'draft',
        is_pinned boolean NOT NULL DEFAULT false,
        is_archived boolean NOT NULL DEFAULT false,
        word_count integer NOT NULL DEFAULT 0 CHECK (word_count >= 0),
        version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        tsv tsvector GENERATED ALWAYS AS (
            setweight(to_tsvector('simple', coalesce(title, '')), 'A') ||
            setweight(to_tsvector('simple', coalesce(content_text, '')), 'B')
        ) STORED,
        CONSTRAINT diary_entries_id_user_unique UNIQUE (id, user_id)
    )
    """,
    "CREATE INDEX diary_entries_user_date_idx ON diary_entries (user_id, entry_date DESC)",
    "CREATE INDEX diary_entries_user_pinned_idx "
    "ON diary_entries (user_id, is_pinned DESC, updated_at DESC)",
    "CREATE INDEX diary_entries_user_archived_idx "
    "ON diary_entries (user_id, is_archived, entry_date DESC)",
    "CREATE INDEX diary_entries_tsv_idx ON diary_entries USING gin (tsv)",
    "CREATE TRIGGER diary_entries_set_updated_at BEFORE UPDATE ON diary_entries "
    "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    """
    CREATE TABLE diary_entry_tags (
        entry_id uuid NOT NULL,
        tag_id uuid NOT NULL,
        user_id uuid NOT NULL,
        PRIMARY KEY (entry_id, tag_id),
        CONSTRAINT diary_entry_tags_entry_fk FOREIGN KEY (entry_id, user_id)
            REFERENCES diary_entries (id, user_id) ON DELETE CASCADE,
        CONSTRAINT diary_entry_tags_tag_fk FOREIGN KEY (tag_id, user_id)
            REFERENCES tags (id, user_id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX diary_entry_tags_tag_idx ON diary_entry_tags (tag_id)",
    """
    CREATE TABLE diary_entry_media (
        entry_id uuid NOT NULL,
        asset_id uuid NOT NULL,
        user_id uuid NOT NULL,
        PRIMARY KEY (entry_id, asset_id),
        CONSTRAINT diary_entry_media_entry_fk FOREIGN KEY (entry_id, user_id)
            REFERENCES diary_entries (id, user_id) ON DELETE CASCADE,
        CONSTRAINT diary_entry_media_asset_fk FOREIGN KEY (asset_id, user_id)
            REFERENCES media_assets (id, user_id) ON DELETE RESTRICT
    )
    """,
    "CREATE INDEX diary_entry_media_asset_idx ON diary_entry_media (asset_id)",
    """
    CREATE TABLE diary_entry_versions (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        entry_id uuid NOT NULL,
        user_id uuid NOT NULL,
        version integer NOT NULL CHECK (version >= 1),
        title varchar(200) NOT NULL,
        document jsonb NOT NULL,
        created_by_user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        created_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT diary_entry_versions_entry_fk FOREIGN KEY (entry_id, user_id)
            REFERENCES diary_entries (id, user_id) ON DELETE CASCADE,
        CONSTRAINT diary_entry_versions_entry_version_unique UNIQUE (entry_id, version)
    )
    """,
    "CREATE INDEX diary_entry_versions_entry_version_idx "
    "ON diary_entry_versions (entry_id, version DESC)",
    # -------------------------------------------------------------- finance
    """
    CREATE TABLE accounts (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name varchar(60) NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 60),
        kind account_kind NOT NULL DEFAULT 'cash',
        currency char(3) NOT NULL DEFAULT 'BDT' CHECK (currency = 'BDT'),
        opening_balance numeric(14, 2) NOT NULL DEFAULT 0
            CHECK (opening_balance BETWEEN -1000000000000 AND 1000000000000),
        credit_limit numeric(14, 2) CHECK (credit_limit IS NULL OR credit_limit > 0),
        is_archived boolean NOT NULL DEFAULT false,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT accounts_id_user_unique UNIQUE (id, user_id),
        CONSTRAINT accounts_id_user_currency_unique UNIQUE (id, user_id, currency),
        CONSTRAINT accounts_card_credit_limit CHECK (kind = 'card' OR credit_limit IS NULL)
    )
    """,
    "CREATE UNIQUE INDEX accounts_user_name_unique ON accounts (user_id, lower(name))",
    "CREATE INDEX accounts_user_kind_idx ON accounts (user_id, kind)",
    "CREATE TRIGGER accounts_set_updated_at BEFORE UPDATE ON accounts "
    "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    """
    CREATE TABLE categories (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name varchar(60) NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 60),
        kind tx_kind NOT NULL,
        color varchar(16),
        icon varchar(32),
        is_archived boolean NOT NULL DEFAULT false,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT categories_id_user_unique UNIQUE (id, user_id),
        CONSTRAINT categories_id_user_kind_unique UNIQUE (id, user_id, kind)
    )
    """,
    "CREATE UNIQUE INDEX categories_user_kind_name_unique "
    "ON categories (user_id, kind, lower(name))",
    "CREATE INDEX categories_user_kind_idx ON categories (user_id, kind)",
    "CREATE TRIGGER categories_set_updated_at BEFORE UPDATE ON categories "
    "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    """
    CREATE TABLE recurring_rules (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        kind tx_kind NOT NULL,
        frequency recurrence_frequency NOT NULL,
        interval_count smallint NOT NULL DEFAULT 1 CHECK (interval_count BETWEEN 1 AND 60),
        starts_on date NOT NULL,
        ends_on date,
        account_id uuid NOT NULL,
        category_id uuid NOT NULL,
        currency char(3) NOT NULL DEFAULT 'BDT' CHECK (currency = 'BDT'),
        amount numeric(14, 2) NOT NULL CHECK (amount > 0 AND amount <= 1000000000000),
        description varchar(200) NOT NULL
            CHECK (length(btrim(description)) BETWEEN 1 AND 200),
        payment_method payment_method,
        is_active boolean NOT NULL DEFAULT true,
        archived_at timestamptz,
        last_error varchar(200),
        last_error_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT recurring_rules_id_user_unique UNIQUE (id, user_id),
        CONSTRAINT recurring_rules_window CHECK (ends_on IS NULL OR ends_on >= starts_on),
        CONSTRAINT recurring_rules_account_fk FOREIGN KEY (account_id, user_id, currency)
            REFERENCES accounts (id, user_id, currency) ON DELETE RESTRICT,
        CONSTRAINT recurring_rules_category_fk FOREIGN KEY (category_id, user_id, kind)
            REFERENCES categories (id, user_id, kind) ON DELETE RESTRICT
    )
    """,
    "CREATE INDEX recurring_rules_user_active_idx ON recurring_rules (user_id, is_active)",
    "CREATE INDEX recurring_rules_user_starts_idx ON recurring_rules (user_id, starts_on)",
    "CREATE TRIGGER recurring_rules_set_updated_at BEFORE UPDATE ON recurring_rules "
    "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    """
    CREATE TABLE transactions (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        account_id uuid NOT NULL,
        category_id uuid NOT NULL,
        kind tx_kind NOT NULL,
        currency char(3) NOT NULL DEFAULT 'BDT' CHECK (currency = 'BDT'),
        amount numeric(14, 2) NOT NULL CHECK (amount > 0 AND amount <= 1000000000000),
        occurred_on date NOT NULL,
        description varchar(200) NOT NULL
            CHECK (length(btrim(description)) BETWEEN 1 AND 200),
        notes text,
        payment_method payment_method,
        recurring_rule_id uuid,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT transactions_id_user_unique UNIQUE (id, user_id),
        CONSTRAINT transactions_account_fk FOREIGN KEY (account_id, user_id, currency)
            REFERENCES accounts (id, user_id, currency) ON DELETE RESTRICT,
        CONSTRAINT transactions_category_fk FOREIGN KEY (category_id, user_id, kind)
            REFERENCES categories (id, user_id, kind) ON DELETE RESTRICT,
        CONSTRAINT transactions_rule_fk FOREIGN KEY (recurring_rule_id, user_id)
            REFERENCES recurring_rules (id, user_id) ON DELETE RESTRICT
    )
    """,
    "CREATE INDEX transactions_user_date_idx ON transactions (user_id, occurred_on DESC)",
    "CREATE INDEX transactions_user_kind_date_idx "
    "ON transactions (user_id, kind, occurred_on DESC)",
    "CREATE INDEX transactions_user_account_date_idx "
    "ON transactions (user_id, account_id, occurred_on DESC)",
    "CREATE INDEX transactions_user_category_date_idx "
    "ON transactions (user_id, category_id, occurred_on DESC)",
    "CREATE INDEX transactions_rule_idx ON transactions (recurring_rule_id)",
    "CREATE TRIGGER transactions_set_updated_at BEFORE UPDATE ON transactions "
    "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    """
    CREATE TABLE transfers (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        from_account_id uuid NOT NULL,
        to_account_id uuid NOT NULL,
        currency char(3) NOT NULL DEFAULT 'BDT' CHECK (currency = 'BDT'),
        amount numeric(14, 2) NOT NULL CHECK (amount > 0 AND amount <= 1000000000000),
        occurred_on date NOT NULL,
        note varchar(200),
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT transfers_id_user_unique UNIQUE (id, user_id),
        CONSTRAINT transfers_distinct_accounts CHECK (from_account_id <> to_account_id),
        CONSTRAINT transfers_from_account_fk
            FOREIGN KEY (from_account_id, user_id, currency)
            REFERENCES accounts (id, user_id, currency) ON DELETE RESTRICT,
        CONSTRAINT transfers_to_account_fk
            FOREIGN KEY (to_account_id, user_id, currency)
            REFERENCES accounts (id, user_id, currency) ON DELETE RESTRICT
    )
    """,
    "CREATE INDEX transfers_user_date_idx ON transfers (user_id, occurred_on DESC)",
    "CREATE INDEX transfers_user_from_idx ON transfers (user_id, from_account_id)",
    "CREATE INDEX transfers_user_to_idx ON transfers (user_id, to_account_id)",
    "CREATE TRIGGER transfers_set_updated_at BEFORE UPDATE ON transfers "
    "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    """
    CREATE TABLE recurring_occurrences (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        rule_id uuid NOT NULL,
        user_id uuid NOT NULL,
        occurrence_on date NOT NULL,
        transaction_id uuid,
        generated_late boolean NOT NULL DEFAULT false,
        created_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT recurring_occurrences_rule_date_unique UNIQUE (rule_id, occurrence_on),
        CONSTRAINT recurring_occurrences_transaction_unique UNIQUE (transaction_id),
        CONSTRAINT recurring_occurrences_rule_fk FOREIGN KEY (rule_id, user_id)
            REFERENCES recurring_rules (id, user_id) ON DELETE CASCADE,
        CONSTRAINT recurring_occurrences_transaction_fk FOREIGN KEY (transaction_id, user_id)
            REFERENCES transactions (id, user_id) ON DELETE RESTRICT
    )
    """,
    "CREATE INDEX recurring_occurrences_user_date_idx "
    "ON recurring_occurrences (user_id, occurrence_on DESC)",
    """
    CREATE TABLE budgets (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        period_month date NOT NULL CHECK (extract(day from period_month) = 1),
        category_id uuid,
        kind tx_kind NOT NULL DEFAULT 'expense' CHECK (kind = 'expense'),
        amount_limit numeric(14, 2) NOT NULL CHECK (amount_limit > 0),
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT budgets_id_user_unique UNIQUE (id, user_id),
        CONSTRAINT budgets_category_fk FOREIGN KEY (category_id, user_id, kind)
            REFERENCES categories (id, user_id, kind) ON DELETE CASCADE
    )
    """,
    "CREATE UNIQUE INDEX budgets_period_unique "
    "ON budgets (user_id, period_month, category_id) NULLS NOT DISTINCT",
    "CREATE INDEX budgets_user_period_idx ON budgets (user_id, period_month)",
    "CREATE TRIGGER budgets_set_updated_at BEFORE UPDATE ON budgets "
    "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    """
    CREATE TABLE bills (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name varchar(120) NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
        amount numeric(14, 2) NOT NULL CHECK (amount > 0 AND amount <= 1000000000000),
        due_on date NOT NULL,
        category_id uuid,
        is_paid boolean NOT NULL DEFAULT false,
        paid_transaction_id uuid,
        recurring_rule_id uuid,
        notes text,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT bills_id_user_unique UNIQUE (id, user_id),
        CONSTRAINT bills_category_fk FOREIGN KEY (category_id, user_id)
            REFERENCES categories (id, user_id) ON DELETE RESTRICT,
        CONSTRAINT bills_paid_transaction_fk FOREIGN KEY (paid_transaction_id, user_id)
            REFERENCES transactions (id, user_id) ON DELETE RESTRICT,
        CONSTRAINT bills_rule_fk FOREIGN KEY (recurring_rule_id, user_id)
            REFERENCES recurring_rules (id, user_id) ON DELETE RESTRICT
    )
    """,
    "CREATE INDEX bills_user_paid_due_idx ON bills (user_id, is_paid, due_on)",
    "CREATE UNIQUE INDEX bills_rule_due_unique ON bills (recurring_rule_id, due_on) "
    "WHERE recurring_rule_id IS NOT NULL",
    "CREATE TRIGGER bills_set_updated_at BEFORE UPDATE ON bills "
    "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    # ---------------------------------------------------------------- tasks
    """
    CREATE TABLE task_categories (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name varchar(60) NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 60),
        color varchar(16),
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT task_categories_id_user_unique UNIQUE (id, user_id)
    )
    """,
    "CREATE UNIQUE INDEX task_categories_user_name_unique "
    "ON task_categories (user_id, lower(name))",
    "CREATE TRIGGER task_categories_set_updated_at BEFORE UPDATE ON task_categories "
    "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    """
    CREATE TABLE tasks (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        title varchar(200) NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 200),
        notes text,
        priority task_priority NOT NULL DEFAULT 'normal',
        status task_status NOT NULL DEFAULT 'pending',
        due_at timestamptz,
        remind_at timestamptz,
        completed_at timestamptz,
        category_id uuid,
        created_at timestamptz NOT NULL DEFAULT now(),
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT tasks_id_user_unique UNIQUE (id, user_id),
        CONSTRAINT tasks_category_fk FOREIGN KEY (category_id, user_id)
            REFERENCES task_categories (id, user_id) ON DELETE RESTRICT
    )
    """,
    "CREATE INDEX tasks_user_status_due_idx ON tasks (user_id, status, due_at)",
    "CREATE INDEX tasks_user_completed_idx ON tasks (user_id, completed_at DESC)",
    "CREATE INDEX tasks_user_remind_idx ON tasks (user_id, remind_at) "
    "WHERE status = 'pending'",
    "CREATE TRIGGER tasks_set_updated_at BEFORE UPDATE ON tasks "
    "FOR EACH ROW EXECUTE FUNCTION set_updated_at()",
    # --------------------------------------------------------------- export
    """
    CREATE TABLE export_jobs (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        status export_status NOT NULL DEFAULT 'queued',
        storage_key varchar(255),
        byte_size bigint CHECK (byte_size IS NULL OR byte_size > 0),
        sha256 char(64),
        expires_at timestamptz,
        error_code varchar(64),
        created_at timestamptz NOT NULL DEFAULT now(),
        completed_at timestamptz
    )
    """,
    "CREATE INDEX export_jobs_user_created_idx ON export_jobs (user_id, created_at DESC)",
    "CREATE INDEX export_jobs_expiry_idx ON export_jobs (expires_at) WHERE status = 'ready'",
)


DOWNGRADE: tuple[str, ...] = (
    """
    DROP TABLE IF EXISTS
        export_jobs,
        tasks,
        task_categories,
        bills,
        budgets,
        recurring_occurrences,
        transfers,
        transactions,
        recurring_rules,
        categories,
        accounts,
        diary_entry_versions,
        diary_entry_media,
        diary_entry_tags,
        diary_entries,
        media_assets,
        tags,
        audit_events,
        mfa_challenges,
        mfa_recovery_codes,
        password_reset_tokens,
        sessions,
        users
    CASCADE
    """,
    "DROP TYPE IF EXISTS export_status",
    "DROP TYPE IF EXISTS task_status",
    "DROP TYPE IF EXISTS task_priority",
    "DROP TYPE IF EXISTS recurrence_frequency",
    "DROP TYPE IF EXISTS payment_method",
    "DROP TYPE IF EXISTS account_kind",
    "DROP TYPE IF EXISTS tx_kind",
    "DROP TYPE IF EXISTS diary_status",
    "DROP TYPE IF EXISTS mfa_state",
    "DROP TYPE IF EXISTS user_status",
    "DROP TYPE IF EXISTS user_role",
    "DROP FUNCTION IF EXISTS set_updated_at()",
)


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
