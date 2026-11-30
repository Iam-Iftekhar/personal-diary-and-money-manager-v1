"""The baseline migration must be reversible, not just applicable."""

from __future__ import annotations

from alembic import command
from sqlalchemy.engine import make_url

from support import TEST_DATABASE_URL, alembic_config, ensure_database, table_names

MIGRATION_DATABASE = "ifty_migration_test"


def _url() -> str:
    return make_url(TEST_DATABASE_URL).set(database=MIGRATION_DATABASE).render_as_string(
        hide_password=False
    )


def test_upgrade_downgrade_upgrade_cycle() -> None:
    ensure_database(MIGRATION_DATABASE)
    url = _url()
    config = alembic_config(url)

    command.upgrade(config, "head")
    after_upgrade = table_names(url)
    assert "users" in after_upgrade
    assert "diary_entry_media" in after_upgrade
    assert len(after_upgrade - {"alembic_version"}) == 23

    command.downgrade(config, "base")
    after_downgrade = table_names(url)
    assert after_downgrade == {"alembic_version"}, after_downgrade

    command.upgrade(config, "head")
    after_second_upgrade = table_names(url)
    assert after_second_upgrade == after_upgrade
